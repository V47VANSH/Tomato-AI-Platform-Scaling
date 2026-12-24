-- A custom model is a provider whose address somebody typed in (docs/decisions/0011). The Platform team can try it at
-- once. Every other team may use it when a second person has approved it (docs/decisions/0015).

ALTER TABLE control.providers
  ADD COLUMN prepared_by uuid REFERENCES control.users (id), -- who wrote what stands there now
  ADD COLUMN approved_by uuid REFERENCES control.users (id),
  -- Worked out by the database, so that everybody who asks means the same by "approved".
  ADD COLUMN is_approved boolean NOT NULL GENERATED ALWAYS AS (NOT is_custom OR approved_by IS NOT NULL) STORED,
  ADD CONSTRAINT nobody_approves_their_own CHECK (approved_by <> prepared_by),
  ADD CONSTRAINT custom_ones_have_an_author CHECK (is_custom = (prepared_by IS NOT NULL)),
  ADD CONSTRAINT only_custom_ones_are_approved CHECK (is_custom OR approved_by IS NULL);

-- A team does not see a custom model that is still being prepared, and not even a mistake in our code could show it.
GRANT SELECT (is_approved) ON control.providers TO control_app;
ALTER POLICY app_reads_shared ON control.providers USING (
  CASE WHEN is_approved THEN (SELECT control.current_team()) IS NOT NULL
  ELSE (SELECT control.current_team()) = control.platform_team() END
);

GRANT EXECUTE ON FUNCTION control.platform_team() TO control_snapshot; -- to say who may use it meanwhile

ALTER TABLE control.change_requests
  DROP CONSTRAINT change_requests_kind_check,
  ADD CONSTRAINT change_requests_kind_check CHECK (kind IN ('budget_cap', 'endpoint')); -- subject: the provider's id

-- A team asks for a cap. For an endpoint, one person of the Platform team asks another one.
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind = 'budget_cap' AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);
GRANT INSERT (team_id, kind, subject, proposal, note, requested_by) ON control.change_requests TO control_platform;
CREATE POLICY platform_asks ON control.change_requests FOR INSERT TO control_platform
  WITH CHECK (
    kind = 'endpoint' AND team_id = control.platform_team() AND requested_by = (SELECT control.current_person())
  );
CREATE POLICY platform_withdraws ON control.change_requests FOR UPDATE TO control_platform
  USING (status = 'waiting')
  WITH CHECK (kind = 'endpoint' AND requested_by = (SELECT control.current_person()) AND status = 'withdrawn');
