-- Takes back everything the other files did, in the opposite order. All traces are lost.

SET LOCAL ROLE function_owner;
DROP TABLE telemetry.traces, telemetry.trace_attempts, telemetry.trace_bodies, telemetry.traffic_minute; -- with all their parts
DROP FUNCTION telemetry.add_traces(jsonb), telemetry.days_ready(), telemetry.prepare_days(),
  telemetry.drop_old_days(text, interval), telemetry.add_day(text, date), telemetry.percentile(bigint[], double precision);
DROP AGGREGATE telemetry.sum_counts(bigint[]);
DROP FUNCTION telemetry.add_counts(bigint[], bigint[]), telemetry.latency_limits(), telemetry.keep_bodies(),
  telemetry.keep_traces(), telemetry.current_team();
RESET ROLE;
REVOKE USAGE ON SCHEMA telemetry FROM ingester, control_app, control_platform;
