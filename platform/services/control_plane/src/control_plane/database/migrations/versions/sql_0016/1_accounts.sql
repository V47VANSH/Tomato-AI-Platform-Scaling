-- A row of "providers" is an account: an address, a key, and the models behind it. So far each belonged to the Platform
-- team. Now any team can add its own, for a provider whom we know or for a server of its own (docs/decisions/0042).
--
-- is_custom means from now on: somebody added it in the console. Without it, the installation did (catalog/real.toml).

ALTER TABLE control.providers
  ADD COLUMN team_id uuid NOT NULL DEFAULT control.platform_team() REFERENCES control.teams (id), -- whose account it is
  ADD COLUMN vendor text, -- which entry of catalog/known.toml. Empty: a server that we do not know
  ADD COLUMN data_level text NOT NULL DEFAULT 'internal' -- the most sensitive data that may be sent there
    CHECK (data_level IN ('public', 'internal', 'confidential', 'restricted')),
  -- Some servers want more headers than the key. Their values can be secret too, so only the names can be read.
  ADD COLUMN header_names text[] NOT NULL DEFAULT '{}',
  ADD COLUMN headers_ciphertext text,
  ADD COLUMN has_credential boolean GENERATED ALWAYS AS (credential_ciphertext IS NOT NULL) STORED,
  DROP CONSTRAINT providers_kind_check,
  ADD CONSTRAINT providers_kind_check CHECK (kind IN ('openai_format', 'anthropic')),
  ADD CONSTRAINT names_go_with_values CHECK ((header_names = '{}') = (headers_ciphertext IS NULL)),
  ADD CONSTRAINT teams_add_in_the_console CHECK (is_custom OR team_id = control.platform_team());
CREATE INDEX providers_by_team ON control.providers (team_id);

-- A model can be added to an account that is approved already. Then only this model waits for a second person.
ALTER TABLE control.models
  ADD COLUMN kind text NOT NULL DEFAULT 'chat' CHECK (kind IN ('chat', 'embedding', 'rerank', 'moderation')),
  ADD COLUMN prepared_by uuid REFERENCES control.users (id), -- empty: the installation added it, so nobody approves it
  ADD COLUMN approved_by uuid REFERENCES control.users (id),
  ADD COLUMN is_approved boolean NOT NULL GENERATED ALWAYS AS (prepared_by IS NULL OR approved_by IS NOT NULL) STORED,
  ADD CONSTRAINT nobody_approves_their_own CHECK (approved_by <> prepared_by);

GRANT SELECT (is_approved) ON control.models TO function_owner;

GRANT CREATE ON SCHEMA control TO function_owner; -- replacing its functions needs this right, for this moment only
SET LOCAL ROLE function_owner;

CREATE OR REPLACE FUNCTION control.keep_provider() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved, is_test)
  VALUES (NEW.id, 'provider', NEW.name, NEW.name, NEW.team_id, NEW.enabled, NEW.is_approved, NEW.is_test)
  ON CONFLICT (id) DO UPDATE SET name = excluded.name, name_for_others = excluded.name, is_on = excluded.is_on,
    is_approved = excluded.is_approved;

  UPDATE control.things
  SET is_on = models.enabled AND NEW.enabled, is_approved = NEW.is_approved AND models.is_approved
  FROM control.models
  WHERE models.id = things.id AND models.provider_id = NEW.id;

  -- What the Platform team approves of its own is for all teams. Whoever wants it for a few takes this line back. The
  -- account of another team stays in that team, until the team gives it to somebody.
  IF NEW.team_id = control.platform_team() AND NEW.is_approved AND (TG_OP = 'INSERT' OR NOT OLD.is_approved) THEN
    INSERT INTO control.grants (thing_id, given_in_team_id, to_kind)
    VALUES (NEW.id, control.platform_team(), 'everyone') ON CONFLICT DO NOTHING;
  END IF;
  RETURN NULL;
END
$$;

CREATE OR REPLACE FUNCTION control.keep_model() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, box_id, is_on, is_approved, is_test)
  SELECT NEW.id, 'model', NEW.alias, NEW.alias, box.team_id, box.id, NEW.enabled AND box.is_on,
    NEW.is_approved AND box.is_approved, box.is_test
  FROM control.things AS box WHERE box.id = NEW.provider_id
  ON CONFLICT (id) DO UPDATE SET name = excluded.name, name_for_others = excluded.name, is_on = excluded.is_on,
    is_approved = excluded.is_approved;
  RETURN NULL;
END
$$;

-- As before, but for one line: a team cannot use even its own thing before it is approved. The Platform team can. It
-- tries a thing before it lets others have it.
CREATE OR REPLACE FUNCTION control.opened_things(
  p_team uuid, p_role uuid DEFAULT NULL, p_person uuid DEFAULT NULL, p_application uuid DEFAULT NULL,
  p_agent uuid DEFAULT NULL
) RETURNS TABLE (thing_id uuid, ends_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  -- A second lock: a page of one team cannot ask about another one, not even by mistake.
  IF session_user = 'control_app' AND p_team IS DISTINCT FROM control.current_team() THEN
    RAISE EXCEPTION 'a team can only ask about itself' USING ERRCODE = 'insufficient_privilege';
  END IF;

  RETURN QUERY
  WITH found AS (
    SELECT things.id, things.is_on, things.is_test, 'infinity'::timestamptz AS until
    FROM control.things WHERE things.team_id = p_team AND (things.is_approved OR p_team = control.platform_team())
    UNION ALL
    SELECT things.id, things.is_on, things.is_test, coalesce(grants.ends_at, 'infinity')
    FROM control.grants
    JOIN control.things ON (things.id = grants.thing_id OR things.box_id = grants.thing_id)
      AND things.team_id = grants.given_in_team_id
    WHERE things.is_approved AND grants.may = 'use' AND (grants.ends_at IS NULL OR grants.ends_at > now())
      AND (grants.to_kind = 'everyone' OR (grants.to_team_id = p_team AND (
        grants.to_kind = 'team' OR grants.to_id = CASE grants.to_kind
          WHEN 'role' THEN p_role WHEN 'person' THEN p_person
          WHEN 'application' THEN p_application WHEN 'agent' THEN p_agent
        END
      )))
  )
  SELECT found.id, nullif(max(found.until), 'infinity')
  FROM found
  WHERE found.is_on
    AND (NOT found.is_test OR EXISTS (SELECT FROM control.teams WHERE teams.id = p_team AND teams.is_eval))
  GROUP BY found.id;
END
$$;

RESET ROLE;
REVOKE CREATE ON SCHEMA control FROM function_owner;

-- Names are for the whole company: callers write "account/model". A team cannot see the accounts of others, so a
-- function looks. An account cannot have the name of a team, because "team/route" is how others call a team's route.
CREATE FUNCTION control.is_account_name_taken(p_name text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (SELECT FROM control.things WHERE kind = 'provider' AND name = p_name)
    OR EXISTS (SELECT FROM control.teams WHERE slug = p_name)
$$;

-- What somebody has approved stays as it was. Our code checks this too, and says it in better words.
CREATE FUNCTION control.keep_what_was_approved() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  v_is_another boolean;
BEGIN
  IF TG_TABLE_NAME = 'providers' THEN
    v_is_another := (NEW.team_id, NEW.name, NEW.kind, NEW.base_url) IS DISTINCT FROM
        (OLD.team_id, OLD.name, OLD.kind, OLD.base_url)
      -- How sensitive its data may be, the Platform team can still change.
      OR (session_user = 'control_app' AND NEW.data_level <> OLD.data_level);
  ELSE
    v_is_another := (NEW.provider_id, NEW.alias, NEW.kind, NEW.upstream_name) IS DISTINCT FROM
      (OLD.provider_id, OLD.alias, OLD.kind, OLD.upstream_name);
  END IF;
  IF OLD.is_approved AND v_is_another THEN
    RAISE EXCEPTION 'what is approved stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;

REVOKE ALL ON FUNCTION control.keep_what_was_approved() FROM PUBLIC;

-- Those that came with the installation. The names are the same in both lists.
UPDATE control.providers SET vendor = name WHERE NOT is_custom AND name IN ('groq', 'gemini', 'openrouter');

UPDATE control.models SET prepared_by = providers.prepared_by, approved_by = providers.approved_by
FROM control.providers WHERE providers.id = provider_id AND providers.is_custom;
SET CONSTRAINTS ALL IMMEDIATE;

CREATE TRIGGER stays_as_approved BEFORE UPDATE ON control.providers
  FOR EACH ROW EXECUTE FUNCTION control.keep_what_was_approved();
CREATE TRIGGER stays_as_approved BEFORE UPDATE ON control.models
  FOR EACH ROW EXECUTE FUNCTION control.keep_what_was_approved();
