-- A copy of a request for a shadow is no request of anybody (docs/decisions/0069). It has a trace, so that it can be compared,
-- and is in none of the summaries. Its money is in the ledger. Three lines are new, all with the word 'shadow'.
SET LOCAL ROLE function_owner; -- it owns all of telemetry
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
      cost_micro_inr, overhead_ms, first_token_ms, total_ms, started_at, data_level, labels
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
    FROM new_rows WHERE kind NOT IN ('tool', 'shadow')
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
  ), summary_of_tools AS (
    INSERT INTO telemetry.tool_calls_hour AS known
    SELECT date_trunc('hour', started_at, 'Asia/Kolkata'), team_id, route, requested_model, count(*),
      count(*) FILTER (WHERE status_code BETWEEN 400 AND 499), count(*) FILTER (WHERE status_code >= 500),
      sum(total_ms)
    FROM new_rows WHERE kind = 'tool'
    GROUP BY 1, 2, 3, 4
    ORDER BY 1, 2, 3, 4
    ON CONFLICT (hour, team_id, server, tool) DO UPDATE SET
      calls = known.calls + EXCLUDED.calls,
      refused = known.refused + EXCLUDED.refused,
      failed = known.failed + EXCLUDED.failed,
      together_ms = known.together_ms + EXCLUDED.together_ms
  ), summary_of_findings AS (
    INSERT INTO telemetry.findings_hour AS known
    SELECT date_trunc('hour', started_at, 'Asia/Kolkata'), team_id, (finding ->> 'policy_id')::uuid,
      finding ->> 'kind', coalesce(finding ->> 'place', ''), coalesce(finding ->> 'action', ''),
      count(DISTINCT request_id)
    FROM new_rows, jsonb_array_elements(guardrail_actions) AS finding
    WHERE new_rows.kind <> 'shadow'
    GROUP BY 1, 2, 3, 4, 5, 6
    ORDER BY 1, 2, 3, 4, 5, 6
    ON CONFLICT (hour, team_id, policy_id, kind, place, action) DO UPDATE SET requests = known.requests + EXCLUDED.requests
  )
  SELECT count(*) INTO added FROM new_rows;
  RETURN added;
END
$$;

CREATE OR REPLACE FUNCTION telemetry.count_use() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  INSERT INTO telemetry.use_hour AS known
  SELECT date_trunc('hour', started_at, 'Asia/Kolkata'), team_id, kind = 'tool', route,
    CASE WHEN kind = 'tool' THEN requested_model ELSE coalesce(served_model, '') END, application, agent_id,
    CASE
      WHEN actor_kind = 'person' THEN actor_id
      WHEN on_behalf_of ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' THEN on_behalf_of::uuid
    END,
    count(*), count(*) FILTER (WHERE status_code BETWEEN 400 AND 499),
    count(*) FILTER (WHERE error_code IS NOT NULL AND status_code NOT BETWEEN 400 AND 499),
    sum(input_tokens), sum(output_tokens), sum(cost_micro_inr), sum(total_ms), max(started_at)
  FROM new_traces WHERE kind <> 'shadow'
  GROUP BY 1, 2, 3, 4, 5, 6, 7, 8
  ORDER BY 1, 2, 3, 4, 5, 6, 7, 8 -- always in the same order, so that two ingesters never wait for each other in a circle
  ON CONFLICT (hour, team_id, is_tool, route, thing, application, agent_id, person_id) DO UPDATE SET
    requests = known.requests + EXCLUDED.requests,
    refused = known.refused + EXCLUDED.refused,
    failed = known.failed + EXCLUDED.failed,
    input_tokens = known.input_tokens + EXCLUDED.input_tokens,
    output_tokens = known.output_tokens + EXCLUDED.output_tokens,
    cost_micro_inr = known.cost_micro_inr + EXCLUDED.cost_micro_inr,
    together_ms = known.together_ms + EXCLUDED.together_ms,
    last_at = greatest(known.last_at, EXCLUDED.last_at);
  RETURN NULL;
END
$$;
RESET ROLE;
