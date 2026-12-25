-- Somebody has used 75, 90, 95 or 100 percent of a budget or a limit. The gateway notices it, and the control plane writes it
-- down here and sends it to the channels of the team.
CREATE TABLE control.alerts (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id), -- whose budget or limit it is
  for_team uuid REFERENCES control.teams (id), -- another team that a limit of the company has nearly stopped
  limit_id uuid, -- null: a budget. Without a reference, because an alert stays when the limit is gone
  name text NOT NULL, -- of the limit at that time. Empty: a budget
  period text NOT NULL,
  subject text NOT NULL DEFAULT '', -- of a limit: "together", or whose use it was
  counter text NOT NULL,
  what text NOT NULL CHECK (what IN ('money', 'tokens', 'requests')),
  percent integer NOT NULL,
  used bigint NOT NULL,
  allowed bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (counter, what, percent, allowed) -- nobody is told the same thing twice
);
CREATE INDEX alerts_by_team ON control.alerts (team_id, created_at DESC);
CREATE INDEX alerts_by_other_team ON control.alerts (for_team, created_at DESC) WHERE for_team IS NOT NULL;

-- Where a team wants to hear about them.
CREATE TABLE control.alert_channels (
  id uuid PRIMARY KEY DEFAULT control.new_id(),
  team_id uuid NOT NULL REFERENCES control.teams (id),
  name text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('slack', 'webhook')),
  address_sealed text NOT NULL, -- whoever knows the address of a chat room can write into it. So it is a secret
  host text NOT NULL, -- of the address, to show
  last_sent_at timestamptz,
  last_problem text NOT NULL DEFAULT '', -- of the newest try. Empty: it worked
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (team_id, name)
);

-- One line for each alert and channel, until it has arrived or we give up.
CREATE TABLE control.alert_deliveries (
  alert_id uuid NOT NULL REFERENCES control.alerts (id) ON DELETE CASCADE,
  channel_id uuid NOT NULL REFERENCES control.alert_channels (id) ON DELETE CASCADE,
  tries integer NOT NULL DEFAULT 0,
  next_try_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (alert_id, channel_id)
);
CREATE INDEX alert_deliveries_by_channel ON control.alert_deliveries (channel_id);

ALTER TABLE control.alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.alert_channels ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.alert_deliveries ENABLE ROW LEVEL SECURITY;

GRANT SELECT ON control.alerts TO control_app;
CREATE POLICY app_own_team ON control.alerts FOR SELECT TO control_app
  USING ((SELECT control.current_team()) IN (team_id, for_team));
GRANT SELECT, DELETE, INSERT (team_id, name, kind, address_sealed, host), UPDATE (last_sent_at, last_problem)
  ON control.alert_channels TO control_app;
CREATE POLICY app_own_team ON control.alert_channels TO control_app USING (team_id = (SELECT control.current_team()));

-- The task that writes alerts down and sends them works for all teams.
GRANT SELECT, INSERT ON control.alerts TO control_platform;
GRANT SELECT, UPDATE (last_sent_at, last_problem) ON control.alert_channels TO control_platform;
GRANT SELECT, INSERT, DELETE, UPDATE (tries, next_try_at) ON control.alert_deliveries TO control_platform;
CREATE POLICY platform_all ON control.alerts TO control_platform USING (true);
CREATE POLICY platform_all ON control.alert_channels TO control_platform USING (true);
CREATE POLICY platform_all ON control.alert_deliveries TO control_platform USING (true);
