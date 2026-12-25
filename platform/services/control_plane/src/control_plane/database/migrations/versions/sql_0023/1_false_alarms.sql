-- Somebody read a request and says: this policy was wrong here. The counts show which policy needs repair.
CREATE TABLE control.false_alarms (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  request_id uuid NOT NULL, -- in the other database, where it is deleted after 90 days
  policy_id uuid NOT NULL, -- a policy can be removed, and the team may not see one of the company. So no reference
  marked_by uuid NOT NULL REFERENCES control.users (id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, request_id, policy_id)
);

ALTER TABLE control.false_alarms ENABLE ROW LEVEL SECURITY;
GRANT SELECT, DELETE, INSERT (team_id, request_id, policy_id, marked_by) ON control.false_alarms TO control_app;
GRANT SELECT ON control.false_alarms TO control_platform;
CREATE POLICY app_own_team ON control.false_alarms TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_reads ON control.false_alarms FOR SELECT TO control_platform USING (true);
