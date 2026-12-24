-- What nobody may do alone: one person asks, and somebody else decides (docs/decisions/0015). So far this is a bigger
-- budget cap. Releases, tools and custom endpoints follow with their own part of the console.

CREATE TABLE control.change_requests (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  kind text NOT NULL CHECK (kind IN ('budget_cap')),
  subject text NOT NULL, -- which one: for a cap, its period
  proposal jsonb NOT NULL, -- what would change, and what it was when somebody asked
  note text NOT NULL, -- why they need it
  requested_by uuid NOT NULL REFERENCES control.users (id),
  status text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'approved', 'refused', 'withdrawn')),
  decided_by uuid REFERENCES control.users (id),
  decided_at timestamptz,
  reason text, -- what the one who decided wrote
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT nobody_decides_on_their_own CHECK (decided_by <> requested_by),
  CHECK ((status = 'waiting') = (decided_at IS NULL)),
  CHECK ((status IN ('approved', 'refused')) = (decided_by IS NOT NULL)) -- so nobody can approve without signing
);

-- One at a time for the same thing. Otherwise it would not be clear which of two was approved.
CREATE UNIQUE INDEX one_waiting_request ON control.change_requests (team_id, kind, subject) WHERE status = 'waiting';
CREATE INDEX change_requests_by_team ON control.change_requests (team_id, id);

ALTER TABLE control.change_requests ENABLE ROW LEVEL SECURITY;

-- A team asks, in the name of whoever is signed in, and that person can take it back. It has no right to the columns
-- with the decision, so it cannot approve anything.
GRANT SELECT, INSERT (team_id, kind, subject, proposal, note, requested_by), UPDATE (status, decided_at)
  ON control.change_requests TO control_app;
CREATE POLICY app_reads ON control.change_requests FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_asks ON control.change_requests FOR INSERT TO control_app
  WITH CHECK (team_id = (SELECT control.current_team()) AND requested_by = (SELECT control.current_person()));
CREATE POLICY app_withdraws ON control.change_requests FOR UPDATE TO control_app
  USING (
    team_id = (SELECT control.current_team()) AND requested_by = (SELECT control.current_person())
    AND status = 'waiting'
  )
  WITH CHECK (status = 'withdrawn');

-- The Platform team decides, once, and signs with its own name.
GRANT SELECT, UPDATE (status, decided_by, decided_at, reason) ON control.change_requests TO control_platform;
CREATE POLICY platform_reads ON control.change_requests FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_decides ON control.change_requests FOR UPDATE TO control_platform
  USING (status = 'waiting')
  WITH CHECK (decided_by = (SELECT control.current_person()));
