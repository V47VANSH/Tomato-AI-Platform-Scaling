-- Who may do what. As in the main database: the ingester can only add, a team sees only its own rows, and whoever works
-- for the platform sees every team's traces, but not the text of any question or answer.

-- The team of the current transaction. The main database has the same function; the two cannot share one.
CREATE FUNCTION telemetry.current_team() RETURNS uuid
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.team', true), '')::uuid $$;

ALTER TABLE telemetry.traces OWNER TO function_owner;
ALTER TABLE telemetry.trace_attempts OWNER TO function_owner;
ALTER TABLE telemetry.trace_bodies OWNER TO function_owner;
ALTER TABLE telemetry.traffic_minute OWNER TO function_owner;
ALTER FUNCTION telemetry.current_team() OWNER TO function_owner;
ALTER FUNCTION telemetry.keep_traces() OWNER TO function_owner;
ALTER FUNCTION telemetry.keep_bodies() OWNER TO function_owner;
ALTER FUNCTION telemetry.latency_limits() OWNER TO function_owner;
ALTER FUNCTION telemetry.add_counts(bigint[], bigint[]) OWNER TO function_owner;
ALTER AGGREGATE telemetry.sum_counts(bigint[]) OWNER TO function_owner;
ALTER FUNCTION telemetry.percentile(bigint[], double precision) OWNER TO function_owner;
ALTER FUNCTION telemetry.add_day(text, date) OWNER TO function_owner;
ALTER FUNCTION telemetry.drop_old_days(text, interval) OWNER TO function_owner;
ALTER FUNCTION telemetry.prepare_days() OWNER TO function_owner;
ALTER FUNCTION telemetry.days_ready() OWNER TO function_owner;
ALTER FUNCTION telemetry.add_traces(jsonb) OWNER TO function_owner;
GRANT USAGE ON SCHEMA telemetry TO ingester, control_app, control_platform;

SET LOCAL ROLE function_owner; -- only an owner may give rights

SELECT telemetry.prepare_days();

ALTER TABLE telemetry.traces ENABLE ROW LEVEL SECURITY;
ALTER TABLE telemetry.trace_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE telemetry.trace_bodies ENABLE ROW LEVEL SECURITY;
ALTER TABLE telemetry.traffic_minute ENABLE ROW LEVEL SECURITY;

GRANT SELECT ON telemetry.traces, telemetry.trace_attempts, telemetry.trace_bodies, telemetry.traffic_minute TO control_app;
CREATE POLICY app_own_team ON telemetry.traces FOR SELECT TO control_app USING (team_id = (SELECT telemetry.current_team()));
CREATE POLICY app_own_team ON telemetry.trace_attempts FOR SELECT TO control_app USING (team_id = (SELECT telemetry.current_team()));
CREATE POLICY app_own_team ON telemetry.trace_bodies FOR SELECT TO control_app USING (team_id = (SELECT telemetry.current_team()));
CREATE POLICY app_own_team ON telemetry.traffic_minute FOR SELECT TO control_app USING (team_id = (SELECT telemetry.current_team()));

GRANT SELECT ON telemetry.traces, telemetry.trace_attempts, telemetry.traffic_minute TO control_platform;
CREATE POLICY platform_reads ON telemetry.traces FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON telemetry.trace_attempts FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON telemetry.traffic_minute FOR SELECT TO control_platform USING (true);

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA telemetry FROM PUBLIC;
GRANT EXECUTE ON FUNCTION telemetry.prepare_days(), telemetry.days_ready(), telemetry.add_traces(jsonb) TO ingester;
GRANT EXECUTE ON FUNCTION telemetry.current_team(), telemetry.latency_limits(), telemetry.add_counts(bigint[], bigint[]),
  telemetry.sum_counts(bigint[]), telemetry.percentile(bigint[], double precision) TO control_app, control_platform;

RESET ROLE;
