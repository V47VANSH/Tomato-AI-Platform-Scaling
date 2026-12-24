DROP POLICY platform_withdraws ON control.change_requests;
DROP POLICY platform_asks ON control.change_requests;
REVOKE INSERT (team_id, kind, subject, proposal, note, requested_by) ON control.change_requests FROM control_platform;
ALTER POLICY app_asks ON control.change_requests
  WITH CHECK (team_id = (SELECT control.current_team()) AND requested_by = (SELECT control.current_person()));

-- What was asked or decided about endpoints goes with them. The audit log still tells of it.
DELETE FROM control.change_requests WHERE kind = 'endpoint';
ALTER TABLE control.change_requests
  DROP CONSTRAINT change_requests_kind_check,
  ADD CONSTRAINT change_requests_kind_check CHECK (kind IN ('budget_cap'));

REVOKE EXECUTE ON FUNCTION control.platform_team() FROM control_snapshot;

-- The version before this one does not know custom models and would open them to every team, so they are switched off.
UPDATE control.providers SET enabled = false WHERE is_custom;
ALTER POLICY app_reads_shared ON control.providers USING ((SELECT control.current_team()) IS NOT NULL);
ALTER TABLE control.providers DROP COLUMN is_approved, DROP COLUMN approved_by, DROP COLUMN prepared_by;
