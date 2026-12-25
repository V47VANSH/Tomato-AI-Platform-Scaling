ALTER TABLE control.api_keys DROP COLUMN application_id; -- and with it both rules and the index
DROP TABLE control.applications;
SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE kind = 'application';
REVOKE EXECUTE ON FUNCTION control.note_settings_change() FROM migrator;
RESET ROLE;
