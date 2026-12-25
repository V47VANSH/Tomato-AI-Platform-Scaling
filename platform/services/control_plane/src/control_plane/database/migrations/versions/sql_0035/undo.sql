-- Takes back what the other files did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE; -- Postgres refuses to change a table that still has something to check
SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE kind = 'prompt';
RESET ROLE;
DROP POLICY owner_reads ON control.change_requests;
REVOKE SELECT (team_id, kind, status, decided_at, proposal) ON control.change_requests FROM function_owner;
REVOKE SELECT (release_needs_approval) ON control.teams FROM function_owner;
ALTER POLICY app_decides ON control.change_requests
  USING (kind = 'access' AND decided_in_team_id = (SELECT control.current_team()) AND status = 'waiting')
  WITH CHECK (
    kind = 'access' AND decided_in_team_id = (SELECT control.current_team())
    AND decided_by = (SELECT control.current_person()) AND status IN ('approved', 'refused')
  );
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind IN ('budget_cap', 'access', 'endpoint', 'tool') AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);
DELETE FROM control.change_requests WHERE kind = 'release';
ALTER TABLE control.change_requests
  DROP CONSTRAINT change_requests_kind_check,
  ADD CONSTRAINT change_requests_kind_check CHECK (kind IN ('budget_cap', 'endpoint', 'access', 'tool')),
  DROP CONSTRAINT who_decides,
  ADD CONSTRAINT only_access_is_decided_elsewhere CHECK (kind = 'access' OR decided_in_team_id = control.platform_team());
DROP TABLE control.prompt_labels, control.prompt_versions, control.prompts;
SET LOCAL ROLE function_owner;
DROP FUNCTION control.keep_prompt(), control.check_release();
RESET ROLE;
DELETE FROM control.things WHERE kind = 'prompt';
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE control.things
  DROP CONSTRAINT things_kind_check,
  ADD CONSTRAINT things_kind_check CHECK (
    kind IN ('provider', 'model', 'route', 'guardrail', 'tool_server', 'tool', 'knowledge_base', 'agent', 'skill')
  );
