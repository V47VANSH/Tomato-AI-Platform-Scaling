-- One version for all settings (docs/decisions/0031). Every change to a setting gives it a new random value, in the same
-- transaction. The database does it, so no code can forget, and a change made by hand counts too.

CREATE TABLE control.settings_version (
  only_row boolean PRIMARY KEY DEFAULT true CHECK (only_row),
  version uuid NOT NULL DEFAULT gen_random_uuid(),
  changed_by xid8 -- the transaction that gave it this value
);
INSERT INTO control.settings_version DEFAULT VALUES;

ALTER TABLE control.settings_version ENABLE ROW LEVEL SECURITY;
CREATE POLICY snapshot_reads ON control.settings_version FOR SELECT TO control_snapshot USING (true);
GRANT SELECT ON control.settings_version TO control_snapshot;

-- SECURITY DEFINER: runs with the rights of its owner. No service may write the version itself.
-- The condition makes the second and every further row of a transaction cost nothing.
CREATE FUNCTION control.note_settings_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  UPDATE control.settings_version
  SET version = gen_random_uuid(), changed_by = pg_current_xact_id()
  WHERE changed_by IS DISTINCT FROM pg_current_xact_id();
  RETURN NULL;
END
$$;

-- DEFERRED: the trigger runs at the very end of the transaction. All changes write the same row, so they wait for each
-- other there, and this keeps the wait short. It also comes after every other lock, so two changes cannot block each other.
DO $$
DECLARE
  settings_table text;
BEGIN
  FOREACH settings_table IN ARRAY ARRAY[
    'users', 'teams', 'roles', 'role_permissions', 'team_members', 'api_keys', 'providers', 'models', 'model_prices',
    'routes', 'route_targets', 'budgets', 'guardrail_policies'
  ] LOOP
    EXECUTE format(
      'CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.%I
       DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change()',
      settings_table
    );
  END LOOP;
END
$$;

-- Last, because only somebody who may run the function can attach it to a table.
GRANT SELECT, UPDATE ON control.settings_version TO function_owner;
CREATE POLICY owner_changes ON control.settings_version TO function_owner USING (true);
-- Giving a function away needs the right to create in its schema, for this moment only.
GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.note_settings_change() OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.note_settings_change() FROM PUBLIC;
RESET ROLE;
