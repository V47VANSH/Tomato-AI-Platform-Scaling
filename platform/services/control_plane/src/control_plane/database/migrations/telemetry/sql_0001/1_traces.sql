-- What happened to each request. A trace explains; money comes only from the ledger in the main database.
--
-- There are parts for each day, because dropping one is instant, and deleting millions of rows is not
-- (docs/decisions/0021). A day here is a day in UTC.

CREATE TABLE telemetry.traces (
  request_id uuid NOT NULL,
  parent_request_id uuid, -- the request of an agent that caused this one
  session_id text,
  team_id uuid NOT NULL,
  api_key_id uuid, -- empty when the caller used a pass from the console
  actor_kind text NOT NULL CHECK (actor_kind IN ('person', 'application', 'agent', 'service')),
  actor_id uuid NOT NULL,
  on_behalf_of text,
  agent_id uuid,
  application text NOT NULL,
  environment text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('live', 'shadow', 'eval')),
  route text NOT NULL,
  strategy text NOT NULL,
  requested_model text NOT NULL,
  served_provider text, -- both empty when nobody answered
  served_model text,
  prompt_version_id uuid,
  status_code integer NOT NULL,
  error_code text, -- can be there although the status is 200: a stream that broke off
  is_stream boolean NOT NULL,
  cache_result text NOT NULL,
  fallback_count integer NOT NULL,
  guardrail_actions jsonb NOT NULL, -- [{"kind": "phone", "count": 2}]
  input_tokens bigint NOT NULL,
  output_tokens bigint NOT NULL,
  cost_micro_inr bigint NOT NULL,
  overhead_ms real NOT NULL, -- our own part of the time
  first_token_ms real,
  total_ms real NOT NULL,
  started_at timestamptz NOT NULL,
  PRIMARY KEY (request_id, started_at)
) PARTITION BY RANGE (started_at);
CREATE INDEX traces_by_team ON telemetry.traces (team_id, started_at);
CREATE INDEX traces_by_session ON telemetry.traces (session_id) WHERE session_id IS NOT NULL;

-- Every provider that was tried.
CREATE TABLE telemetry.trace_attempts (
  request_id uuid NOT NULL,
  started_at timestamptz NOT NULL, -- of the request
  attempt_no integer NOT NULL,
  team_id uuid NOT NULL,
  provider text NOT NULL,
  model text NOT NULL,
  outcome text NOT NULL,
  status_code integer,
  breaker_state text NOT NULL,
  is_chaos boolean NOT NULL,
  latency_ms integer NOT NULL,
  PRIMARY KEY (request_id, started_at, attempt_no)
) PARTITION BY RANGE (started_at);

-- The text of question and answer, without personal data. Apart from the traces, because it is large, kept for a
-- shorter time, and fewer people may read it.
CREATE TABLE telemetry.trace_bodies (
  request_id uuid NOT NULL,
  started_at timestamptz NOT NULL, -- of the request
  team_id uuid NOT NULL,
  request_redacted jsonb NOT NULL,
  response_redacted jsonb,
  PRIMARY KEY (request_id, started_at)
) PARTITION BY RANGE (started_at);

-- The summary for the dashboard.
CREATE TABLE telemetry.traffic_minute (
  minute timestamptz NOT NULL,
  team_id uuid NOT NULL,
  route text NOT NULL,
  served_model text NOT NULL, -- '' when nobody answered: a key cannot be empty
  requests bigint NOT NULL,
  errors bigint NOT NULL, -- of ours and of the providers, not mistakes of a caller
  cache_hits bigint NOT NULL,
  fallbacks bigint NOT NULL,
  latency_counts bigint[] NOT NULL, -- how many requests fell into each range of telemetry.latency_limits()
  PRIMARY KEY (minute, team_id, route, served_model)
);
CREATE INDEX traffic_minute_by_team ON telemetry.traffic_minute (team_id, minute);
