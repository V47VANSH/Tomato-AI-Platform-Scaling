-- Asking for access. Somebody of the team that owns the thing decides, or of the asker's own team if that keeps it for
-- chosen people. So far only the Platform team decided about requests.

ALTER TABLE control.change_requests
  ADD COLUMN decided_in_team_id uuid NOT NULL DEFAULT control.platform_team() REFERENCES control.teams (id),
  DROP CONSTRAINT change_requests_kind_check,
  ADD CONSTRAINT change_requests_kind_check CHECK (kind IN ('budget_cap', 'endpoint', 'access')),
  ADD CONSTRAINT only_access_is_decided_elsewhere CHECK (
    kind = 'access' OR decided_in_team_id = control.platform_team()
  );
CREATE INDEX change_requests_by_decider ON control.change_requests (decided_in_team_id, id);

GRANT INSERT (decided_in_team_id), UPDATE (decided_by, reason) ON control.change_requests TO control_app;
GRANT INSERT (decided_in_team_id) ON control.change_requests TO control_platform;
ALTER POLICY app_reads ON control.change_requests USING (
  team_id = (SELECT control.current_team()) OR decided_in_team_id = (SELECT control.current_team())
);
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind IN ('budget_cap', 'access') AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);
-- An update has to pass "USING" of one rule and "WITH CHECK" of one rule, not necessarily of the same. So each of them
-- has to be safe alone.
CREATE POLICY app_decides ON control.change_requests FOR UPDATE TO control_app
  USING (kind = 'access' AND decided_in_team_id = (SELECT control.current_team()) AND status = 'waiting')
  WITH CHECK (
    kind = 'access' AND decided_in_team_id = (SELECT control.current_team())
    AND decided_by = (SELECT control.current_person()) AND status IN ('approved', 'refused')
  );
ALTER POLICY app_withdraws ON control.change_requests
  WITH CHECK (status = 'withdrawn' AND requested_by = (SELECT control.current_person()));

-- The right to decide who may use what covers more than tools and knowledge now, so it has a shorter name.
ALTER TABLE control.role_permissions DISABLE TRIGGER USER;
UPDATE control.role_permissions SET permission = 'access.manage' WHERE permission = 'role_access.manage';
ALTER TABLE control.role_permissions ENABLE TRIGGER USER;
