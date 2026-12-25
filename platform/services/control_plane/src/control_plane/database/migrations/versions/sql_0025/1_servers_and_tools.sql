-- A tool is something that a model can ask for: look up an order, write to a chat room. Tools sit in a server, as models sit
-- in a provider account. A virtual server is a team's own choice of tools from several servers, as a route is of models
-- (docs/decisions/0053).

ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check
    CHECK (kind IN ('provider', 'model', 'route', 'guardrail', 'tool_server', 'tool'));

CREATE TABLE control.tool_servers (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- whose it is
  name text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9]+(-[a-z0-9]+)*$'), -- part of its address, so for the whole company
  description text NOT NULL DEFAULT '',
  kind text NOT NULL CHECK (kind IN ('remote', 'virtual')),
  url text, -- where it is
  credential_ciphertext text, -- our key there, encrypted
  has_credential boolean NOT NULL GENERATED ALWAYS AS (credential_ciphertext IS NOT NULL) STORED,
  header_names text[] NOT NULL DEFAULT '{}', -- sent besides the key
  headers_ciphertext text,
  data_level text NOT NULL DEFAULT 'internal'
    CHECK (data_level IN ('public', 'internal', 'confidential', 'restricted')), -- the most sensitive data that may go there
  enabled boolean NOT NULL DEFAULT true,
  prepared_by uuid NOT NULL REFERENCES control.users (id),
  approved_by uuid REFERENCES control.users (id),
  -- A virtual one leads only to tools that somebody has approved already.
  is_approved boolean NOT NULL GENERATED ALWAYS AS (kind = 'virtual' OR approved_by IS NOT NULL) STORED,
  looked_at timestamptz, -- when we last asked it for its tools
  problem text NOT NULL DEFAULT '', -- why that did not work. Empty: it did
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT a_virtual_one_is_nowhere CHECK ((kind = 'virtual') = (url IS NULL)),
  CONSTRAINT nobody_approves_their_own CHECK (approved_by <> prepared_by)
);
CREATE INDEX tool_servers_by_team ON control.tool_servers (team_id);

CREATE TABLE control.tools (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  server_id uuid NOT NULL REFERENCES control.tool_servers (id) ON DELETE CASCADE,
  name text NOT NULL CHECK (name ~ '^[A-Za-z0-9_.-]{1,128}$'), -- as the server calls it
  description text NOT NULL DEFAULT '', -- in the words of the server
  own_description text, -- ours, which the model reads instead. Null: that of the server
  input_schema jsonb NOT NULL CHECK (jsonb_typeof(input_schema) = 'object'),
  says_effect text NOT NULL DEFAULT 'unknown', -- what the server claims about itself
  effect text NOT NULL DEFAULT 'unknown', -- what counts here. It begins as that claim, until somebody corrects it
  needs_approval boolean NOT NULL DEFAULT true, -- a person looks at each call
  enabled boolean NOT NULL DEFAULT false,
  is_gone boolean NOT NULL DEFAULT false, -- the server does not have it any more
  prepared_by uuid REFERENCES control.users (id),
  approved_by uuid REFERENCES control.users (id),
  is_approved boolean NOT NULL GENERATED ALWAYS AS (approved_by IS NOT NULL) STORED,
  UNIQUE (server_id, name),
  CONSTRAINT known_effects CHECK (
    effect IN ('read', 'write', 'destroy', 'unknown') AND says_effect IN ('read', 'write', 'destroy', 'unknown')
  ),
  CONSTRAINT nobody_approves_their_own CHECK (approved_by <> prepared_by)
);

CREATE TABLE control.virtual_tools (
  server_id uuid NOT NULL REFERENCES control.tool_servers (id) ON DELETE CASCADE,
  tool_id uuid NOT NULL REFERENCES control.tools (id) ON DELETE CASCADE,
  name text NOT NULL CHECK (name ~ '^[A-Za-z0-9_.-]{1,64}$'), -- under which it appears there
  PRIMARY KEY (server_id, tool_id),
  UNIQUE (server_id, name)
);
CREATE INDEX virtual_tools_by_tool ON control.virtual_tools (tool_id);

-- What was approved stays as it was. When a server changes what a tool is, its approval ends in the same moment.
CREATE FUNCTION control.keep_approved_tool() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF OLD.approved_by IS NOT NULL AND NEW.approved_by IS NOT NULL AND (
    (NEW.server_id, NEW.name, NEW.description, NEW.input_schema)
      IS DISTINCT FROM (OLD.server_id, OLD.name, OLD.description, OLD.input_schema)
    -- Stricter is always possible.
    OR array_position(ARRAY['read', 'write', 'destroy', 'unknown'], NEW.effect)
      < array_position(ARRAY['read', 'write', 'destroy', 'unknown'], OLD.effect)
    OR (OLD.needs_approval AND NOT NEW.needs_approval)
    OR NEW.own_description IS DISTINCT FROM OLD.own_description
  ) THEN
    RAISE EXCEPTION 'what is approved stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;

CREATE FUNCTION control.keep_approved_tool_server() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF (NEW.team_id, NEW.name, NEW.kind) IS DISTINCT FROM (OLD.team_id, OLD.name, OLD.kind)
    OR (OLD.approved_by IS NOT NULL AND NEW.approved_by IS NOT NULL AND (
      NEW.url IS DISTINCT FROM OLD.url
      -- How sensitive its data may be, the Platform team can still change.
      OR (session_user = 'control_app' AND NEW.data_level <> OLD.data_level)
    ))
  THEN
    RAISE EXCEPTION 'what is approved stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;

-- Also the names of teams: a team cannot take the name that another one would get in front of its own.
CREATE FUNCTION control.is_server_name_taken(p_name text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (SELECT FROM control.things WHERE kind = 'tool_server' AND name = p_name)
    OR EXISTS (SELECT FROM control.teams WHERE slug = p_name)
$$;

CREATE FUNCTION control.keep_tool_server() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, is_on, is_approved)
  VALUES (NEW.id, 'tool_server', NEW.name, NEW.name, NEW.team_id, NEW.enabled, NEW.kind = 'virtual' OR NEW.approved_by IS NOT NULL)
  ON CONFLICT (id) DO UPDATE SET is_on = excluded.is_on, is_approved = excluded.is_approved;

  UPDATE control.things
  SET is_on = tools.enabled AND NOT tools.is_gone AND NEW.enabled,
    is_approved = NEW.approved_by IS NOT NULL AND tools.approved_by IS NOT NULL
  FROM control.tools WHERE tools.id = things.id AND tools.server_id = NEW.id;
  RETURN NULL;
END
$$;

CREATE FUNCTION control.keep_tool() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO control.things (id, kind, name, name_for_others, team_id, box_id, is_on, is_approved)
  SELECT NEW.id, 'tool', box.name || '/' || NEW.name, box.name || '/' || NEW.name, box.team_id, box.id,
    NEW.enabled AND NOT NEW.is_gone AND box.is_on, NEW.approved_by IS NOT NULL AND box.is_approved
  FROM control.things AS box WHERE box.id = NEW.server_id
  ON CONFLICT (id) DO UPDATE SET is_on = excluded.is_on, is_approved = excluded.is_approved;
  RETURN NULL;
END
$$;

CREATE TRIGGER stays_as_approved BEFORE UPDATE ON control.tool_servers
  FOR EACH ROW EXECUTE FUNCTION control.keep_approved_tool_server();
CREATE TRIGGER stays_as_approved BEFORE UPDATE ON control.tools
  FOR EACH ROW EXECUTE FUNCTION control.keep_approved_tool();
CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.tool_servers
  FOR EACH ROW EXECUTE FUNCTION control.keep_tool_server();
CREATE TRIGGER is_a_thing AFTER INSERT OR UPDATE ON control.tools
  FOR EACH ROW EXECUTE FUNCTION control.keep_tool();
CREATE TRIGGER is_no_thing_any_more AFTER DELETE ON control.tool_servers
  FOR EACH ROW EXECUTE FUNCTION control.forget_thing();
CREATE TRIGGER is_no_thing_any_more AFTER DELETE ON control.tools
  FOR EACH ROW EXECUTE FUNCTION control.forget_thing();
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.tool_servers
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.tools
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.virtual_tools
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change();
