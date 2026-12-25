-- Who may see and change which rows (as in sql_0001/4_row_rules.sql).

ALTER TABLE control.guardrail_groups ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.policies ENABLE ROW LEVEL SECURITY;

GRANT SELECT, DELETE, INSERT (team_id, name, description, checks), UPDATE (name, description, checks)
  ON control.guardrail_groups TO control_app;
CREATE POLICY app_own_team ON control.guardrail_groups TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_reads_shared ON control.guardrail_groups FOR SELECT TO control_app
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));

GRANT SELECT, DELETE,
  INSERT (
    team_id, name, group_id, covers, chosen_teams, places, is_on, only_watches, only_for, exceptions, message
  ),
  UPDATE (name, group_id, covers, chosen_teams, places, is_on, only_watches, only_for, exceptions, message)
  ON control.policies TO control_app;
CREATE POLICY app_reads ON control.policies FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_adds ON control.policies FOR INSERT TO control_app WITH CHECK (
  team_id = (SELECT control.current_team())
  AND group_id IN (SELECT thing_id FROM control.opened_things((SELECT control.current_team())))
);
-- Without the question about the group: who has lost a group must still be able to switch the policy off.
CREATE POLICY app_changes ON control.policies FOR UPDATE TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_removes ON control.policies FOR DELETE TO control_app
  USING (team_id = (SELECT control.current_team()));

-- People of the Platform team can look at the settings of every team.
GRANT SELECT ON control.guardrail_groups, control.policies TO control_platform, control_snapshot, function_owner;
CREATE POLICY platform_reads ON control.guardrail_groups FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.policies FOR SELECT TO control_platform USING (true);
CREATE POLICY snapshot_reads ON control.guardrail_groups FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.policies FOR SELECT TO control_snapshot USING (true);
CREATE POLICY owner_reads ON control.guardrail_groups FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.policies FOR SELECT TO function_owner USING (true);

GRANT CREATE ON SCHEMA control TO function_owner; -- giving a function away needs this right, for this moment only
ALTER FUNCTION control.keep_guardrail_group() OWNER TO function_owner;
ALTER FUNCTION control.company_policies(uuid) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.keep_guardrail_group(), control.company_policies(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.company_policies(uuid) TO control_app, control_platform;
RESET ROLE;

-- Rules for the whole company are a right of its own, and only the Platform team can have it.
ALTER TABLE control.role_permissions DISABLE TRIGGER USER;
INSERT INTO control.role_permissions (role_id, team_id, permission)
SELECT id, team_id, 'platform.guardrails.manage' FROM control.roles
WHERE is_default AND name = 'Admin' AND team_id = control.platform_team();
ALTER TABLE control.role_permissions ENABLE TRIGGER USER;
