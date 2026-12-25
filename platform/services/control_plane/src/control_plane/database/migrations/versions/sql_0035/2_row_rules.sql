-- Who may see and change which rows (as in sql_0001/4_row_rules.sql).
ALTER TABLE control.prompts ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.prompt_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.prompt_labels ENABLE ROW LEVEL SECURITY;

GRANT SELECT, DELETE, INSERT (team_id, name, description), UPDATE (description) ON control.prompts TO control_app;
CREATE POLICY app_own_team ON control.prompts TO control_app
  USING (team_id = (SELECT control.current_team())) WITH CHECK (team_id = (SELECT control.current_team()));
CREATE POLICY app_reads_shared ON control.prompts FOR SELECT TO control_app
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));

GRANT SELECT, INSERT (
  prompt_id, team_id, number, messages, variables, model, temperature, max_tokens, answer_schema, note, created_by
) ON control.prompt_versions TO control_app;
CREATE POLICY app_sees_its_own ON control.prompt_versions FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_adds_its_own ON control.prompt_versions FOR INSERT TO control_app WITH CHECK (
  team_id = (SELECT control.current_team()) AND created_by = (SELECT control.current_person())
  AND prompt_id IN (SELECT id FROM control.prompts WHERE team_id = (SELECT control.current_team()))
);

GRANT SELECT, DELETE, INSERT (prompt_id, team_id, label, version_id, changed_by), UPDATE (version_id, changed_by, changed_at)
  ON control.prompt_labels TO control_app;
CREATE POLICY app_own_team ON control.prompt_labels TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (
    team_id = (SELECT control.current_team()) AND changed_by = (SELECT control.current_person())
    AND prompt_id IN (SELECT id FROM control.prompts WHERE team_id = (SELECT control.current_team()))
  );

-- The Platform team sees which prompts there are, and not what they say.
GRANT SELECT ON control.prompts, control.prompt_labels TO control_platform;
GRANT SELECT (id, prompt_id, team_id, number, created_at) ON control.prompt_versions TO control_platform;
CREATE POLICY platform_reads ON control.prompts FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.prompt_versions FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.prompt_labels FOR SELECT TO control_platform USING (true);

GRANT SELECT ON control.prompts, control.prompt_versions, control.prompt_labels TO control_snapshot;
CREATE POLICY snapshot_reads ON control.prompts FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.prompt_versions FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.prompt_labels FOR SELECT TO control_snapshot USING (true);

-- Releases are asked for and decided in the same team.
ALTER TABLE control.change_requests
  DROP CONSTRAINT change_requests_kind_check,
  ADD CONSTRAINT change_requests_kind_check CHECK (kind IN ('budget_cap', 'endpoint', 'access', 'tool', 'release')),
  DROP CONSTRAINT only_access_is_decided_elsewhere,
  ADD CONSTRAINT who_decides CHECK (CASE kind
    WHEN 'access' THEN true
    WHEN 'release' THEN decided_in_team_id = team_id
    ELSE decided_in_team_id = control.platform_team()
  END);
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind IN ('budget_cap', 'access', 'endpoint', 'tool', 'release') AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);
ALTER POLICY app_decides ON control.change_requests
  USING (kind IN ('access', 'release') AND decided_in_team_id = (SELECT control.current_team()) AND status = 'waiting')
  WITH CHECK (
    kind IN ('access', 'release') AND decided_in_team_id = (SELECT control.current_team())
    AND decided_by = (SELECT control.current_person()) AND status IN ('approved', 'refused')
  );

GRANT SELECT (team_id, kind, status, decided_at, proposal) ON control.change_requests TO function_owner;
GRANT SELECT (release_needs_approval) ON control.teams TO function_owner;
CREATE POLICY owner_reads ON control.change_requests FOR SELECT TO function_owner USING (true);

GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.keep_prompt() OWNER TO function_owner;
ALTER FUNCTION control.check_release() OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;
SET LOCAL ROLE function_owner;
REVOKE ALL ON FUNCTION control.keep_prompt(), control.check_release() FROM PUBLIC;
INSERT INTO audit.allowed_actions (service, kind) VALUES ('control_app', 'prompt');
RESET ROLE;
