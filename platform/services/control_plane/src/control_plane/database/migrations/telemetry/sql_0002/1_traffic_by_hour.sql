-- A summary of the traces by hour, for the pages about a week or a month.
--
-- A month of 40 busy teams is 5 million rows by minute, and 86,000 by hour. Adding them up takes seconds or a tenth of
-- one. The rows by minute are kept for a week from now on: they show what happened in the last hour.

CREATE TABLE telemetry.traffic_hour (
  hour timestamptz NOT NULL, -- the hours of India, as in billing.usage_hour. Only so do 24 of them make a day there
  team_id uuid NOT NULL,
  route text NOT NULL,
  served_model text NOT NULL, -- '' when nobody answered
  requests bigint NOT NULL,
  errors bigint NOT NULL,
  cache_hits bigint NOT NULL,
  fallbacks bigint NOT NULL,
  latency_counts bigint[] NOT NULL,
  PRIMARY KEY (hour, team_id, route, served_model)
);
CREATE INDEX traffic_hour_by_team ON telemetry.traffic_hour (team_id, hour);

CREATE FUNCTION telemetry.keep_minutes() RETURNS interval
LANGUAGE sql IMMUTABLE AS $$ SELECT interval '7 days' $$;

-- The ingester calls it every hour.
CREATE FUNCTION telemetry.forget_minutes() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  DELETE FROM telemetry.traffic_minute WHERE minute < now() - telemetry.keep_minutes()
$$;

ALTER TABLE telemetry.traffic_hour OWNER TO function_owner;
ALTER FUNCTION telemetry.keep_minutes() OWNER TO function_owner;
ALTER FUNCTION telemetry.forget_minutes() OWNER TO function_owner;
SET LOCAL ROLE function_owner; -- only an owner may read every row, change a function and give rights

INSERT INTO telemetry.traffic_hour
SELECT date_trunc('hour', minute, 'Asia/Kolkata'), team_id, route, served_model,
  sum(requests), sum(errors), sum(cache_hits), sum(fallbacks), telemetry.sum_counts(latency_counts)
FROM telemetry.traffic_minute
GROUP BY 1, 2, 3, 4;

ALTER TABLE telemetry.traffic_hour ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON telemetry.traffic_hour TO control_app, control_platform;
CREATE POLICY app_own_team ON telemetry.traffic_hour FOR SELECT TO control_app USING (team_id = (SELECT telemetry.current_team()));
CREATE POLICY platform_reads ON telemetry.traffic_hour FOR SELECT TO control_platform USING (true);

-- Adds traces, as contracts/events/trace.v1.schema.json describes them, and returns how many were new. A trace that is
-- there already changes nothing, also not in the two summaries. One that is older than what we keep is ignored.
CREATE OR REPLACE FUNCTION telemetry.add_traces(p_records jsonb) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  added integer;
BEGIN
  -- Usually the parts are there. After a long outage a trace can belong to an earlier day.
  PERFORM telemetry.add_day(name, days.day)
  FROM (
    SELECT DISTINCT ((record ->> 'started_at')::timestamptz AT TIME ZONE 'UTC')::date AS day
    FROM jsonb_array_elements(p_records) AS record
  ) AS days, (
    VALUES ('traces', telemetry.keep_traces()), ('trace_attempts', telemetry.keep_traces()), ('trace_bodies', telemetry.keep_bodies())
  ) AS tables (name, keep)
  WHERE days.day + 1 > ((now() - keep) AT TIME ZONE 'UTC')::date;

  WITH incoming AS (
    SELECT record, (jsonb_populate_record(NULL::telemetry.traces, record)).*
    FROM jsonb_array_elements(p_records) AS record
    -- NOT FALSE: one without a day stays here, so that the table refuses it and somebody hears about it.
    WHERE (((record ->> 'started_at')::timestamptz AT TIME ZONE 'UTC')::date + 1
      > ((now() - telemetry.keep_traces()) AT TIME ZONE 'UTC')::date) IS NOT FALSE
  ), new_rows AS (
    INSERT INTO telemetry.traces
    SELECT request_id, parent_request_id, session_id, team_id, api_key_id, actor_kind, actor_id, on_behalf_of, agent_id,
      application, environment, kind, route, strategy, requested_model, served_provider, served_model, prompt_version_id,
      status_code, error_code, is_stream, cache_result, fallback_count, guardrail_actions, input_tokens, output_tokens,
      cost_micro_inr, overhead_ms, first_token_ms, total_ms, started_at
    FROM incoming
    ORDER BY request_id -- always in the same order, so that two ingesters never wait for each other in a circle
    ON CONFLICT DO NOTHING
    RETURNING *
  ), attempts AS (
    INSERT INTO telemetry.trace_attempts
    SELECT incoming.request_id, incoming.started_at, attempt.attempt_no, incoming.team_id, attempt.provider, attempt.model,
      attempt.outcome, attempt.status_code, attempt.breaker_state, attempt.is_chaos, attempt.latency_ms
    FROM incoming
    JOIN new_rows USING (request_id, started_at),
      jsonb_populate_recordset(NULL::telemetry.trace_attempts, incoming.record -> 'attempts') AS attempt
    ON CONFLICT DO NOTHING -- the same trace can be in p_records twice
  ), bodies AS (
    INSERT INTO telemetry.trace_bodies
    SELECT incoming.request_id, incoming.started_at, incoming.team_id, incoming.record -> 'request_redacted',
      nullif(incoming.record -> 'response_redacted', 'null')
    FROM incoming
    JOIN new_rows USING (request_id, started_at)
    WHERE (incoming.started_at AT TIME ZONE 'UTC')::date + 1 > ((now() - telemetry.keep_bodies()) AT TIME ZONE 'UTC')::date
    ON CONFLICT DO NOTHING
  ), ranges AS (
    SELECT date_trunc('minute', started_at) AS minute, team_id, route, coalesce(served_model, '') AS served_model,
      width_bucket(total_ms, telemetry.latency_limits()) + 1 AS place,
      count(*) AS requests,
      count(*) FILTER (WHERE error_code IS NOT NULL AND status_code NOT BETWEEN 400 AND 499) AS errors,
      count(*) FILTER (WHERE cache_result IN ('exact_hit', 'semantic_hit')) AS cache_hits,
      count(*) FILTER (WHERE fallback_count > 0) AS fallbacks
    FROM new_rows
    GROUP BY 1, 2, 3, 4, 5
  ), minutes AS (
    SELECT minute, team_id, route, served_model, sum(requests) AS requests, sum(errors) AS errors,
      sum(cache_hits) AS cache_hits, sum(fallbacks) AS fallbacks, (
        SELECT array_agg(coalesce((
          SELECT same.requests FROM ranges AS same
          WHERE (same.minute, same.team_id, same.route, same.served_model, same.place)
            = (ranges.minute, ranges.team_id, ranges.route, ranges.served_model, places.place)
        ), 0) ORDER BY places.place)
        FROM generate_series(1, cardinality(telemetry.latency_limits()) + 1) AS places (place)
      ) AS latency_counts
    FROM ranges
    GROUP BY minute, team_id, route, served_model
  ), summary_by_minute AS (
    INSERT INTO telemetry.traffic_minute AS known
    SELECT * FROM minutes
    ORDER BY minute, team_id, route, served_model
    ON CONFLICT (minute, team_id, route, served_model) DO UPDATE SET
      requests = known.requests + EXCLUDED.requests,
      errors = known.errors + EXCLUDED.errors,
      cache_hits = known.cache_hits + EXCLUDED.cache_hits,
      fallbacks = known.fallbacks + EXCLUDED.fallbacks,
      latency_counts = telemetry.add_counts(known.latency_counts, EXCLUDED.latency_counts)
  ), summary_by_hour AS (
    INSERT INTO telemetry.traffic_hour AS known
    SELECT date_trunc('hour', minute, 'Asia/Kolkata') AS hour, team_id, route, served_model,
      sum(requests), sum(errors), sum(cache_hits), sum(fallbacks), telemetry.sum_counts(latency_counts)
    FROM minutes
    GROUP BY 1, 2, 3, 4
    ORDER BY 1, 2, 3, 4
    ON CONFLICT (hour, team_id, route, served_model) DO UPDATE SET
      requests = known.requests + EXCLUDED.requests,
      errors = known.errors + EXCLUDED.errors,
      cache_hits = known.cache_hits + EXCLUDED.cache_hits,
      fallbacks = known.fallbacks + EXCLUDED.fallbacks,
      latency_counts = telemetry.add_counts(known.latency_counts, EXCLUDED.latency_counts)
  )
  SELECT count(*) INTO added FROM new_rows;
  RETURN added;
END
$$;

REVOKE ALL ON FUNCTION telemetry.keep_minutes(), telemetry.forget_minutes() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION telemetry.forget_minutes() TO ingester;
RESET ROLE;
