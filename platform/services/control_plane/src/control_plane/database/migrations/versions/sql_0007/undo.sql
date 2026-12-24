-- Takes back everything the other files did, in the opposite order.

SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE kind IN ('budget', 'guardrail', 'request');
DROP FUNCTION control.find_person(text);
RESET ROLE;
DROP POLICY owner_finds ON control.users;
REVOKE SELECT (id, email, disabled_at) ON control.users FROM function_owner;

DROP POLICY platform_changes_custom_roles ON control.role_permissions;
CREATE POLICY platform_changes_its_own ON control.role_permissions TO control_platform
  USING (team_id IS NULL OR team_id = control.platform_team())
  WITH CHECK (
    team_id = control.platform_team()
    OR (team_id IS NULL AND EXISTS (SELECT FROM control.roles WHERE id = role_id AND roles.team_id IS NULL))
  );
DROP POLICY platform_changes_custom_roles ON control.roles;
CREATE POLICY platform_changes_its_own ON control.roles TO control_platform
  USING (team_id IS NULL OR team_id = control.platform_team());
DROP POLICY only_in_your_own_name ON control.api_keys;
DROP POLICY revoked_is_final ON control.api_keys;

DROP TRIGGER an_admin_stays ON control.users;
DROP TRIGGER an_admin_stays ON control.team_members;
DROP FUNCTION control.note_disabled_person(), control.note_lost_admin(), control.check_an_admin_stays(uuid),
  control.is_admin_role(uuid, uuid);
