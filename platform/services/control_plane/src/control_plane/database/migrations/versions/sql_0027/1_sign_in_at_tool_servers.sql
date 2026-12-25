-- At some tool servers everybody works with their own account there: my mails, my tickets. So each person signs in once, and
-- the gateway calls as that person (docs/decisions/0055).
ALTER TABLE control.tool_servers
  ADD COLUMN sign_in text NOT NULL DEFAULT 'key' CHECK (sign_in IN ('key', 'person')), -- 'key': everybody uses the company's, or none
  ADD COLUMN client_ciphertext text, -- our own name and password for signing in there, if we must have one. Encrypted
  ADD COLUMN has_client boolean NOT NULL GENERATED ALWAYS AS (client_ciphertext IS NOT NULL) STORED,
  ADD CONSTRAINT people_sign_in_at_real_servers CHECK (sign_in = 'key' OR kind = 'remote');
GRANT SELECT (sign_in, has_client), INSERT (sign_in, client_ciphertext), UPDATE (sign_in, client_ciphertext)
  ON control.tool_servers TO control_app;

-- What a person got when they signed in. Only a gateway can open it.
CREATE TABLE control.tool_sign_ins (
  server_id uuid NOT NULL REFERENCES control.tool_servers (id) ON DELETE CASCADE,
  person_id uuid NOT NULL REFERENCES control.users (id) ON DELETE CASCADE,
  ciphertext text NOT NULL,
  ends_at timestamptz, -- when it has to be renewed. Null: the server did not say
  signed_in_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (server_id, person_id)
);

-- Somebody was sent there and has not come back yet.
CREATE TABLE control.tool_sign_ins_begun (
  state text PRIMARY KEY, -- comes back with them, and nobody can guess it
  server_id uuid NOT NULL REFERENCES control.tool_servers (id) ON DELETE CASCADE,
  person_id uuid NOT NULL REFERENCES control.users (id) ON DELETE CASCADE,
  ciphertext text NOT NULL,
  begun_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX tool_sign_ins_begun_by_age ON control.tool_sign_ins_begun (begun_at);

-- Everybody sees and changes only their own, also the admin of a team and the Platform team.
ALTER TABLE control.tool_sign_ins ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.tool_sign_ins_begun ENABLE ROW LEVEL SECURITY;
GRANT DELETE, SELECT, INSERT (server_id, person_id, ciphertext, ends_at), UPDATE (ciphertext, ends_at, signed_in_at)
  ON control.tool_sign_ins TO control_app;
GRANT DELETE, SELECT, INSERT (state, server_id, person_id, ciphertext) ON control.tool_sign_ins_begun TO control_app;
CREATE POLICY app_has_its_own ON control.tool_sign_ins TO control_app
  USING (person_id = (SELECT control.current_person()))
  WITH CHECK (person_id = (SELECT control.current_person()) AND server_id IN (SELECT id FROM control.tool_servers));
CREATE POLICY app_has_its_own ON control.tool_sign_ins_begun TO control_app
  USING (person_id = (SELECT control.current_person()))
  WITH CHECK (person_id = (SELECT control.current_person()) AND server_id IN (SELECT id FROM control.tool_servers));

-- For the gateway, which asks for one of them when that person calls a tool.
GRANT SELECT, DELETE, UPDATE (ciphertext, ends_at) ON control.tool_sign_ins TO control_platform;
CREATE POLICY platform_renews ON control.tool_sign_ins TO control_platform USING (true);

-- Also for a server that another team has shared: whoever may use it can sign in there.
CREATE FUNCTION control.read_sign_in_client(p_server uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT client_ciphertext FROM control.tool_servers
  WHERE id = p_server AND (
    team_id = control.current_team()
    OR id IN (SELECT control.known_things(control.current_team()))
    OR id IN (SELECT box_id FROM control.things WHERE id IN (SELECT control.known_things(control.current_team())))
  )
$$;
GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.read_sign_in_client(uuid) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.read_sign_in_client(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.read_sign_in_client(uuid) TO control_app;
RESET ROLE;

-- Whether people send their own data there under their own name is part of what was approved.
CREATE OR REPLACE FUNCTION control.keep_approved_tool_server() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF (NEW.team_id, NEW.name, NEW.kind) IS DISTINCT FROM (OLD.team_id, OLD.name, OLD.kind)
    OR (OLD.approved_by IS NOT NULL AND NEW.approved_by IS NOT NULL AND (
      (NEW.url, NEW.sign_in) IS DISTINCT FROM (OLD.url, OLD.sign_in)
      -- How sensitive its data may be, the Platform team can still change.
      OR (session_user = 'control_app' AND NEW.data_level <> OLD.data_level)
    ))
  THEN
    RAISE EXCEPTION 'what is approved stays as it is' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
