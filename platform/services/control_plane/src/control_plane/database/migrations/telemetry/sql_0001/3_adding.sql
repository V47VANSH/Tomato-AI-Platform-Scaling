-- How traces come in, and how their summary is read.

-- The upper ends of the ranges in which waiting times are counted, in milliseconds. The last range has no end.
-- Counts can be added up over minutes and teams. A percentile cannot, so it is worked out from the counts at the end.
CREATE FUNCTION telemetry.latency_limits() RETURNS double precision[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT ARRAY[
    5, 10, 25, 50, 75, 100, 150, 200, 300, 400, 500, 750, 1000, 1500, 2000, 3000, 4000, 5000, 7500,
    10000, 15000, 20000, 30000, 45000, 60000, 90000
  ]::double precision[]
$$;

-- Adds two lists of counts, place by place.
CREATE FUNCTION telemetry.add_counts(p_one bigint[], p_other bigint[]) RETURNS bigint[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT array_agg(coalesce(one, 0) + coalesce(other, 0) ORDER BY place)
  FROM unnest(p_one, p_other) WITH ORDINALITY AS both_lists (one, other, place)
$$;

-- sum() for lists of counts.
CREATE AGGREGATE telemetry.sum_counts(bigint[]) (SFUNC = telemetry.add_counts, STYPE = bigint[], INITCOND = '{}');

-- The time within which this share of the requests ended: 0.95 for p95. Within a range we assume that the requests are
-- spread evenly. NULL if there were none.
CREATE FUNCTION telemetry.percentile(p_counts bigint[], p_share double precision) RETURNS double precision
LANGUAGE sql IMMUTABLE AS $$
  WITH ranges AS (
    SELECT place, number,
      sum(number) OVER (ORDER BY place) AS until_here,
      sum(number) OVER () * p_share AS wanted,
      coalesce((telemetry.latency_limits())[place - 1], 0) AS lower_end,
      -- Nobody knows how long the longest ones took. The end of the range before is an honest "at least".
      coalesce((telemetry.latency_limits())[place], (telemetry.latency_limits())[place - 1]) AS upper_end
    FROM unnest(p_counts) WITH ORDINALITY AS counts (number, place)
  )
  SELECT lower_end + (upper_end - lower_end) * (wanted - (until_here - number)) / number
  FROM ranges
  WHERE number > 0 AND until_here >= wanted
  ORDER BY place
  LIMIT 1
$$;

-- Adds traces, as contracts/events/trace.v1.schema.json describes them, and returns how many were new. A trace that is
-- there already changes nothing, also not in the summary. One that is older than what we keep is ignored.
CREATE FUNCTION telemetry.add_traces(p_records jsonb) RETURNS integer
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
  ), summary AS (
    INSERT INTO telemetry.traffic_minute AS known
    SELECT minute, team_id, route, served_model, sum(requests), sum(errors), sum(cache_hits), sum(fallbacks), (
      SELECT array_agg(coalesce((
        SELECT same.requests FROM ranges AS same
        WHERE (same.minute, same.team_id, same.route, same.served_model, same.place)
          = (ranges.minute, ranges.team_id, ranges.route, ranges.served_model, places.place)
      ), 0) ORDER BY places.place)
      FROM generate_series(1, cardinality(telemetry.latency_limits()) + 1) AS places (place)
    )
    FROM ranges
    GROUP BY minute, team_id, route, served_model
    ORDER BY minute, team_id, route, served_model
    ON CONFLICT (minute, team_id, route, served_model) DO UPDATE SET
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
