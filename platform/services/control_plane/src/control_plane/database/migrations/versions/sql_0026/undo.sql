-- Takes back what the other file did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE;
CREATE OR REPLACE FUNCTION control.keep_approved_tool() RETURNS trigger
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

DELETE FROM control.tool_servers WHERE kind = 'openapi';
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE control.tools DROP COLUMN call;
ALTER TABLE control.tool_servers
  DROP CONSTRAINT tool_servers_kind_check,
  ADD CONSTRAINT tool_servers_kind_check CHECK (kind IN ('remote', 'virtual'));
