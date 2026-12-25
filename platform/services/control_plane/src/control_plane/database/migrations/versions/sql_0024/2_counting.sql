-- The ingester's functions. add_usage is the one of migration 0017, and also adds to billing.limit_use.
GRANT CREATE ON SCHEMA control TO function_owner; -- for this moment only
SET LOCAL ROLE function_owner;

CREATE OR REPLACE FUNCTION billing.add_usage(p_records jsonb) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  added integer;
BEGIN
  -- Usually the parts are there. After a long outage a record can belong to an older month.
  PERFORM billing.add_month(months.at)
  FROM (SELECT DISTINCT (record ->> 'occurred_at')::timestamptz AS at FROM jsonb_array_elements(p_records) AS record) AS months;

  WITH new_rows AS (
    INSERT INTO billing.usage_ledger
      (request_id, team_id, api_key_id, model_id, price_id, input_tokens, cache_read_tokens, cache_write_tokens,
       output_tokens, cost_micro_inr, is_estimated, occurred_at)
    SELECT request_id, team_id, api_key_id, model_id, price_id, input_tokens,
      coalesce(cache_read_tokens, 0), coalesce(cache_write_tokens, 0), -- most records do not have them
      output_tokens, cost_micro_inr, is_estimated, occurred_at
    FROM jsonb_populate_recordset(NULL::billing.usage_ledger, p_records)
    ORDER BY request_id -- always in the same order, so that two ingesters never wait for each other in a circle
    ON CONFLICT DO NOTHING
    RETURNING *
  ), summary AS (
    INSERT INTO billing.usage_hour AS known (hour, team_id, model_id, requests, input_tokens, output_tokens, cost_micro_inr)
    SELECT date_trunc('hour', occurred_at, 'Asia/Kolkata'), team_id, model_id,
      count(*), sum(input_tokens), sum(output_tokens), sum(cost_micro_inr)
    FROM new_rows
    GROUP BY 1, 2, 3
    ORDER BY 1, 2, 3
    ON CONFLICT (hour, team_id, model_id) DO UPDATE SET
      requests = known.requests + EXCLUDED.requests,
      input_tokens = known.input_tokens + EXCLUDED.input_tokens,
      output_tokens = known.output_tokens + EXCLUDED.output_tokens,
      cost_micro_inr = known.cost_micro_inr + EXCLUDED.cost_micro_inr
  ), counted AS (
    -- DISTINCT: the same record can stand twice in one batch.
    SELECT DISTINCT new_rows.request_id, entry ->> 'counter' AS counter, (entry ->> 'limit_id')::uuid AS limit_id,
      entry ->> 'subject' AS subject, (entry ->> 'ends_at')::timestamptz AS ends_at,
      cost_micro_inr AS micro_inr, input_tokens + output_tokens AS tokens,
      CASE WHEN (record ->> 'is_check')::boolean THEN 0 ELSE 1 END AS requests
    FROM new_rows
    JOIN jsonb_array_elements(p_records) AS record ON (record ->> 'request_id')::uuid = new_rows.request_id
    CROSS JOIN LATERAL jsonb_array_elements(coalesce(record -> 'counted_in', '[]')) AS entry
  ), limits AS (
    INSERT INTO billing.limit_use AS known (counter, limit_id, subject, ends_at, micro_inr, tokens, requests)
    SELECT counter, min(limit_id::text)::uuid, min(subject), min(ends_at), sum(micro_inr), sum(tokens), sum(requests)
    FROM counted
    GROUP BY counter
    ORDER BY counter
    ON CONFLICT (counter) DO UPDATE SET
      micro_inr = known.micro_inr + EXCLUDED.micro_inr,
      tokens = known.tokens + EXCLUDED.tokens,
      requests = known.requests + EXCLUDED.requests
  )
  SELECT count(*) INTO added FROM new_rows;
  RETURN added;
END
$$;

-- If Redis has lost its counters, the ingester fills those of the limits with this.
CREATE FUNCTION billing.limits_in_use() RETURNS TABLE (
  counter text, ends_at timestamptz, micro_inr bigint, tokens bigint, requests bigint
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT counter, ends_at, micro_inr, tokens, requests FROM billing.limit_use WHERE ends_at IS NULL OR ends_at > now()
$$;

-- What ended long ago, or belongs to a limit that is gone. The ledger still has every request.
CREATE FUNCTION billing.forget_limit_use() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  DELETE FROM billing.limit_use
  WHERE ends_at < now() - interval '100 days' OR limit_id NOT IN (SELECT id FROM control.limits)
$$;

-- What a team is told about the limits of the company that count for it, and what it has used of them as a team.
CREATE FUNCTION control.company_limits(p_team uuid) RETURNS TABLE (
  id uuid, name text, for_each text, period text, limit_micro_inr bigint, limit_tokens bigint, limit_requests bigint,
  only_warns boolean, micro_inr bigint, tokens bigint, requests bigint
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT limits.id, limits.name, for_each, period, limit_micro_inr, limit_tokens, limit_requests, only_warns,
    coalesce(used.micro_inr, 0), coalesce(used.tokens, 0), coalesce(used.requests, 0)
  FROM control.limits
  LEFT JOIN billing.limit_use AS used
    ON used.limit_id = limits.id AND used.subject = 'team:' || p_team AND (used.ends_at IS NULL OR used.ends_at > now())
  WHERE (covers = 'all' OR (covers = 'chosen' AND p_team = ANY (chosen_teams)))
    -- A second lock: a page of one team cannot ask about another one, not even by mistake.
    AND (session_user <> 'control_app' OR p_team = control.current_team())
  ORDER BY limits.name
$$;

-- What one person may still use, in one team: the limits for each person, of the team and of the company.
CREATE FUNCTION control.limits_of_person(p_team uuid, p_person uuid) RETURNS TABLE (
  id uuid, name text, is_companys boolean, period text, limit_micro_inr bigint, limit_tokens bigint,
  limit_requests bigint, only_warns boolean, micro_inr bigint, tokens bigint, requests bigint
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT limits.id, limits.name, covers <> 'own', period, limit_micro_inr, limit_tokens, limit_requests, only_warns,
    coalesce(used.micro_inr, 0), coalesce(used.tokens, 0), coalesce(used.requests, 0)
  FROM control.limits
  LEFT JOIN billing.limit_use AS used
    ON used.limit_id = limits.id AND used.subject = 'person:' || p_person
      AND (used.ends_at IS NULL OR used.ends_at > now())
  WHERE for_each = 'person'
    AND (covers = 'all' OR p_team = ANY (chosen_teams) OR (covers = 'own' AND limits.team_id = p_team))
    AND (session_user <> 'control_app' OR p_team = control.current_team())
  ORDER BY limits.name
$$;

REVOKE ALL ON FUNCTION billing.limits_in_use(), billing.forget_limit_use(), control.company_limits(uuid),
  control.limits_of_person(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION billing.limits_in_use(), billing.forget_limit_use() TO ingester;
GRANT EXECUTE ON FUNCTION control.company_limits(uuid), control.limits_of_person(uuid, uuid)
  TO control_app, control_platform;
RESET ROLE;
REVOKE CREATE ON SCHEMA control FROM function_owner;
