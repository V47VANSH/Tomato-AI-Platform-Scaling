-- Prompts that are written once and used by name (docs/decisions/0065). A program says "refund-reply", and which text that is can
-- change without a new release of the program.

ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check CHECK (
    kind IN ('provider', 'model', 'route', 'guardrail', 'tool_server', 'tool', 'knowledge_base', 'agent', 'skill', 'prompt')
  );

CREATE TABLE control.prompts (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  name text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$'), -- callers write it into their code
  description text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX prompts_by_team ON control.prompts (team_id);

-- Never changed. A better text is a new version, and going back means that a label points to an older one.
CREATE TABLE control.prompt_versions (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  prompt_id uuid NOT NULL REFERENCES control.prompts (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id), -- again, so that the row rules need no other table
  number integer NOT NULL CHECK (number > 0),
  messages jsonb NOT NULL CHECK (jsonb_typeof(messages) = 'array' AND messages <> '[]'), -- [{"role": "system", "content": "Help {{name}}."}]
  variables jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(variables) = 'array'), -- [{"name": "tone", "usual": "friendly"}]. usual is null: the caller has to say it
  model text, -- a model or a route, for callers who ask for "auto". NULL: the default route of the caller's team
  temperature numeric(3, 2) CHECK (temperature BETWEEN 0 AND 2), -- this and the next two count if the caller says nothing else
  max_tokens integer CHECK (max_tokens > 0),
  answer_schema jsonb CHECK (jsonb_typeof(answer_schema) = 'object'), -- the JSON Schema of the answer. NULL: any text
  note text NOT NULL DEFAULT '', -- what is new
  created_by uuid NOT NULL REFERENCES control.users (id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (prompt_id, number),
  UNIQUE (prompt_id, id)
);

-- "production" is what callers get who name neither a label nor a version.
CREATE TABLE control.prompt_labels (
  prompt_id uuid NOT NULL REFERENCES control.prompts (id) ON DELETE CASCADE,
  team_id uuid NOT NULL REFERENCES control.teams (id),
  label text NOT NULL CHECK (label ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  version_id uuid NOT NULL,
  changed_by uuid NOT NULL REFERENCES control.users (id),
  changed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (prompt_id, label),
  FOREIGN KEY (prompt_id, version_id) REFERENCES control.prompt_versions (prompt_id, id)
);

CREATE FUNCTION control.keep_prompt() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND (NEW.team_id, NEW.name) IS DISTINCT FROM (OLD.team_id, OLD.name) THEN
    RAISE EXCEPTION 'whose it is and its name stay' USING ERRCODE = 'check_violation';
  END IF;
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved)
  VALUES (NEW.id, 'prompt', NEW.name, NEW.name, NEW.team_id, true, true)
  ON CONFLICT (id) DO NOTHING;
  RETURN NULL;
END
$$;

-- Where a team wants a second person for releases, "production" moves only together with an approval of exactly this version.
-- The program checks it too. Here it also counts for whoever has a way around the program.
CREATE FUNCTION control.check_release() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF NEW.label = 'production' AND (SELECT release_needs_approval FROM control.teams WHERE id = NEW.team_id) AND NOT EXISTS (
    SELECT FROM control.change_requests
    WHERE team_id = NEW.team_id AND kind = 'release' AND status = 'approved' AND decided_at = now() -- in this transaction
      AND proposal ->> 'version_id' = NEW.version_id::text
  ) THEN
    RAISE EXCEPTION 'a second person has to approve this release' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.prompts FOR EACH ROW EXECUTE FUNCTION control.keep_prompt();
CREATE TRIGGER is_no_thing_any_more AFTER DELETE ON control.prompts FOR EACH ROW EXECUTE FUNCTION control.forget_thing();
CREATE TRIGGER needs_approval BEFORE INSERT OR UPDATE ON control.prompt_labels
  FOR EACH ROW EXECUTE FUNCTION control.check_release();

CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.prompts
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.prompt_versions
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.prompt_labels
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
