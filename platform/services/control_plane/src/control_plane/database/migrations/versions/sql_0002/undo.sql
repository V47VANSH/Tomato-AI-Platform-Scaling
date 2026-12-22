-- Takes back everything the other file did, in the opposite order. The whole audit log is lost.

SET LOCAL ROLE function_owner;
DROP FUNCTION audit.append(text, uuid, text, text, text, text, text, uuid, jsonb, jsonb, text, inet);
RESET ROLE;
DROP FUNCTION audit.first_broken_entry(uuid);
SET LOCAL ROLE function_owner;
DROP FUNCTION audit.hash_entry(audit.audit_log);
DROP TABLE audit.allowed_actions, audit.audit_log;
RESET ROLE;
REVOKE USAGE ON SCHEMA audit FROM control_app, control_platform, agent_runtime;

REVOKE EXECUTE ON FUNCTION control.current_team() FROM function_owner;
REVOKE USAGE ON SCHEMA control FROM function_owner;
