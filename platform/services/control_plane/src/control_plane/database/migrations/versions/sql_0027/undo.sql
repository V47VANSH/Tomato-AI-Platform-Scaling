-- Takes back what the other file did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE;
CREATE OR REPLACE FUNCTION control.keep_approved_tool_server() RETURNS trigger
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

DROP TABLE control.tool_sign_ins_begun, control.tool_sign_ins;
SET LOCAL ROLE function_owner;
DROP FUNCTION control.read_sign_in_client(uuid);
RESET ROLE;
ALTER TABLE control.tool_servers
  DROP CONSTRAINT people_sign_in_at_real_servers, DROP COLUMN has_client, DROP COLUMN client_ciphertext, DROP COLUMN sign_in;
