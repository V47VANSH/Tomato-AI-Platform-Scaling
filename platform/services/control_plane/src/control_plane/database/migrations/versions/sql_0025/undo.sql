-- Takes back what the other files did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE control.role_permissions DISABLE TRIGGER USER;
DELETE FROM control.role_permissions WHERE permission IN ('tools.prepare', 'tools.manage');
INSERT INTO control.role_permissions (role_id, team_id, permission)
SELECT role_id, team_id, 'platform.mcp_servers.prepare' FROM control.role_permissions
WHERE permission = 'platform.routes.prepare';
ALTER TABLE control.role_permissions ENABLE TRIGGER USER;
SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE service IN ('control_app', 'control_platform') AND kind = 'tool';
RESET ROLE;
DELETE FROM control.change_requests WHERE kind = 'tool';
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind IN ('budget_cap', 'access', 'endpoint') AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);
ALTER TABLE control.change_requests
  DROP CONSTRAINT change_requests_kind_check,
  ADD CONSTRAINT change_requests_kind_check CHECK (kind IN ('budget_cap', 'endpoint', 'access'));

DROP TABLE control.virtual_tools, control.tools, control.tool_servers;
DROP FUNCTION control.forbid_own_approval(), control.keep_approved_tool(), control.keep_approved_tool_server();
SET LOCAL ROLE function_owner;
DROP FUNCTION control.keep_tool(), control.keep_tool_server(), control.is_server_name_taken(text),
  control.read_server_keys(uuid);
RESET ROLE;
DELETE FROM control.things WHERE kind IN ('tool_server', 'tool');
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check CHECK (kind IN ('provider', 'model', 'route', 'guardrail'));
