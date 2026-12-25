-- Tool servers follow the provider accounts: whoever prepares those prepares these, and a second person approves.
ALTER TABLE control.change_requests
  DROP CONSTRAINT change_requests_kind_check,
  ADD CONSTRAINT change_requests_kind_check CHECK (kind IN ('budget_cap', 'endpoint', 'access', 'tool'));
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind IN ('budget_cap', 'access', 'endpoint', 'tool') AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);

SET LOCAL ROLE function_owner;
INSERT INTO audit.allowed_actions (service, kind) VALUES ('control_app', 'tool'), ('control_platform', 'tool');
RESET ROLE;

ALTER TABLE control.role_permissions DISABLE TRIGGER USER;
-- The Platform team prepares its own servers with the same right as every team.
DELETE FROM control.role_permissions WHERE permission = 'platform.mcp_servers.prepare';
INSERT INTO control.role_permissions (role_id, team_id, permission)
SELECT role_id, team_id, replace(permission, 'accounts.', 'tools.') FROM control.role_permissions
WHERE permission IN ('accounts.prepare', 'accounts.manage');
ALTER TABLE control.role_permissions ENABLE TRIGGER USER;
