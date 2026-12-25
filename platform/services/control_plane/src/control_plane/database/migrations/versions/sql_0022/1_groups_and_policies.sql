-- A group is a list of checks: secrets, own words, SQL that changes data. It is a thing like a model or a route, so a team
-- can give it to others. A policy says when a group runs, and for whom (docs/decisions/0050).

ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check CHECK (kind IN ('provider', 'model', 'route', 'guardrail'));

CREATE TABLE control.guardrail_groups (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- whose it is
  name text NOT NULL CHECK (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  description text NOT NULL DEFAULT '',
  checks jsonb NOT NULL CHECK (jsonb_typeof(checks) = 'array' AND checks <> '[]'), -- domain/checks.py says what is in it
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, name)
);

CREATE TABLE control.policies (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- who made it
  name text NOT NULL,
  group_id uuid NOT NULL REFERENCES control.guardrail_groups (id), -- a group in use cannot be deleted
  -- Whom it is for. A rule for other teams comes from the Platform team, and those teams cannot change it.
  covers text NOT NULL DEFAULT 'own' CHECK (covers IN ('own', 'all', 'chosen')),
  chosen_teams uuid[] NOT NULL DEFAULT '{}',
  places text[] NOT NULL
    CHECK (places <> '{}' AND places <@ ARRAY['question', 'answer', 'before_tool', 'after_tool', 'passage']),
  is_on boolean NOT NULL DEFAULT true,
  only_watches boolean NOT NULL DEFAULT false, -- it writes down what it finds, and changes nothing
  only_for jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(only_for) = 'array'), -- all of these must hold
  exceptions jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(exceptions) = 'array'), -- one of these is enough
  message text NOT NULL DEFAULT '', -- what a refused caller reads. Empty: the usual words
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, name),
  CONSTRAINT only_the_platform_covers_others CHECK (covers = 'own' OR team_id = control.platform_team()),
  CONSTRAINT teams_go_with_chosen CHECK ((covers = 'chosen') = (chosen_teams <> '{}'))
);
CREATE INDEX policies_by_group ON control.policies (group_id);

CREATE FUNCTION control.keep_guardrail_group() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id)
  SELECT NEW.id, 'guardrail', NEW.name, CASE WHEN is_platform THEN NEW.name ELSE slug || '/' || NEW.name END, teams.id
  FROM control.teams WHERE teams.id = NEW.team_id
  ON CONFLICT (id) DO UPDATE SET name = excluded.name, name_for_others = excluded.name_for_others;
  RETURN NULL;
END
$$;

-- What a team is told about the rules of the company: that they are there, where they look and for what kind of thing. The
-- words and patterns in them can be secret themselves.
CREATE FUNCTION control.company_policies(p_team uuid) RETURNS TABLE (
  id uuid, name text, group_name text, kinds text[], places text[], only_watches boolean
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT policies.id, policies.name, guardrail_groups.name,
    ARRAY(SELECT DISTINCT found ->> 'kind' FROM jsonb_array_elements(checks) AS found ORDER BY 1), places, only_watches
  FROM control.policies JOIN control.guardrail_groups ON guardrail_groups.id = group_id
  WHERE is_on AND (covers = 'all' OR (covers = 'chosen' AND p_team = ANY (chosen_teams)))
    -- A second lock: a page of one team cannot ask about another one, not even by mistake.
    AND (session_user <> 'control_app' OR p_team = control.current_team())
  ORDER BY policies.name
$$;

SET LOCAL ROLE function_owner; -- only somebody who may run a function can attach it to a table
GRANT EXECUTE ON FUNCTION control.forget_thing() TO migrator;
RESET ROLE;

CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.guardrail_groups
  FOR EACH ROW EXECUTE FUNCTION control.keep_guardrail_group();
CREATE TRIGGER is_no_thing_any_more AFTER DELETE ON control.guardrail_groups
  FOR EACH ROW EXECUTE FUNCTION control.forget_thing();
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.guardrail_groups
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.policies
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
