-- Who used what, and what it cost. The ledger is the truth about money: one row for each request, never changed.
--
-- Nobody has the right to write to these tables. The ingester calls billing.add_usage, which can only add
-- (docs/decisions/0038).

CREATE TABLE billing.usage_ledger (
  request_id uuid NOT NULL,
  -- No foreign keys. A payment that happened must be written down, even if a team or model were missing here.
  team_id uuid NOT NULL,
  api_key_id uuid, -- empty when the caller used a pass from the console
  model_id uuid NOT NULL,
  price_id uuid NOT NULL,
  input_tokens bigint NOT NULL CHECK (input_tokens >= 0),
  output_tokens bigint NOT NULL CHECK (output_tokens >= 0),
  cost_micro_inr bigint NOT NULL CHECK (cost_micro_inr >= 0),
  is_estimated boolean NOT NULL, -- the provider did not say how much it was, so we counted
  occurred_at timestamptz NOT NULL,
  -- The record itself says when it occurred, so the same record always has the same key, however often it is delivered.
  PRIMARY KEY (request_id, occurred_at)
) PARTITION BY RANGE (occurred_at);
CREATE INDEX usage_ledger_by_team ON billing.usage_ledger (team_id, occurred_at);

-- The hours of India. They begin at half past in UTC, and only so do 24 of them make a day in India.
CREATE TABLE billing.usage_hour (
  hour timestamptz NOT NULL,
  team_id uuid NOT NULL,
  model_id uuid NOT NULL,
  requests bigint NOT NULL,
  input_tokens bigint NOT NULL,
  output_tokens bigint NOT NULL,
  cost_micro_inr bigint NOT NULL,
  PRIMARY KEY (hour, team_id, model_id)
);
CREATE INDEX usage_hour_by_team ON billing.usage_hour (team_id, hour);

-- Creates the part of the ledger for one month of India, if it is missing.
CREATE FUNCTION billing.add_month(p_at timestamptz) RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  first timestamp := date_trunc('month', p_at AT TIME ZONE 'Asia/Kolkata');
  part text := 'usage_ledger_' || to_char(first, 'YYYY_MM');
BEGIN
  IF to_regclass('billing.' || part) IS NOT NULL THEN
    RETURN;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('billing.add_month', 0)); -- two ingesters may both find it missing
  EXECUTE format(
    'CREATE TABLE IF NOT EXISTS billing.%I PARTITION OF billing.usage_ledger FOR VALUES FROM (%L) TO (%L)',
    part, first AT TIME ZONE 'Asia/Kolkata', (first + interval '1 month') AT TIME ZONE 'Asia/Kolkata'
  );
  -- The rules of the ledger do not count for whoever asks a part of it directly. Without rules of its own, nobody can.
  EXECUTE format('ALTER TABLE billing.%I ENABLE ROW LEVEL SECURITY', part);
END
$$;

-- Creates the parts for this month and the next two. Creating one stops everybody for a moment, so it is better done
-- weeks before it is needed.
CREATE FUNCTION billing.prepare_months() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT billing.add_month(now() + ahead * interval '1 month') FROM generate_series(0, 2) AS ahead
$$;

-- Adds usage records, as contracts/events/usage.v1.schema.json describes them, and returns how many were new. A record
-- that is there already changes nothing. The summary is part of the same step, so the two can never disagree.
CREATE FUNCTION billing.add_usage(p_records jsonb) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  added integer;
BEGIN
  -- Usually the parts are there. After a long outage a record can belong to an older month.
  PERFORM billing.add_month(months.at)
  FROM (SELECT DISTINCT (record ->> 'occurred_at')::timestamptz AS at FROM jsonb_array_elements(p_records) AS record) AS months;

  WITH new_rows AS (
    INSERT INTO billing.usage_ledger
      (request_id, team_id, api_key_id, model_id, price_id, input_tokens, output_tokens, cost_micro_inr, is_estimated, occurred_at)
    SELECT request_id, team_id, api_key_id, model_id, price_id, input_tokens, output_tokens, cost_micro_inr, is_estimated, occurred_at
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
  )
  SELECT count(*) INTO added FROM new_rows;
  RETURN added;
END
$$;

-- What each team has spent since the beginning of a day, since the beginning of a month, and ever. If Redis has lost its
-- counters, the ingester fills them again with this.
CREATE FUNCTION billing.spent(p_day timestamptz, p_month timestamptz) RETURNS TABLE (
  team_id uuid,
  day_micro_inr bigint, day_tokens bigint,
  month_micro_inr bigint, month_tokens bigint,
  total_micro_inr bigint, total_tokens bigint
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT usage.team_id,
    coalesce(sum(cost_micro_inr) FILTER (WHERE hour >= p_day), 0)::bigint,
    coalesce(sum(input_tokens + output_tokens) FILTER (WHERE hour >= p_day), 0)::bigint,
    coalesce(sum(cost_micro_inr) FILTER (WHERE hour >= p_month), 0)::bigint,
    coalesce(sum(input_tokens + output_tokens) FILTER (WHERE hour >= p_month), 0)::bigint,
    sum(cost_micro_inr)::bigint,
    sum(input_tokens + output_tokens)::bigint
  FROM billing.usage_hour AS usage
  GROUP BY usage.team_id
$$;

-- Nobody can log in as function_owner, so nobody can use its right to write.
ALTER TABLE billing.usage_ledger OWNER TO function_owner;
ALTER TABLE billing.usage_hour OWNER TO function_owner;
ALTER FUNCTION billing.add_month(timestamptz) OWNER TO function_owner;
ALTER FUNCTION billing.prepare_months() OWNER TO function_owner;
ALTER FUNCTION billing.add_usage(jsonb) OWNER TO function_owner;
ALTER FUNCTION billing.spent(timestamptz, timestamptz) OWNER TO function_owner;
GRANT USAGE ON SCHEMA billing TO ingester, control_app, control_platform;

SET LOCAL ROLE function_owner; -- only an owner may give rights

SELECT billing.prepare_months();

ALTER TABLE billing.usage_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing.usage_hour ENABLE ROW LEVEL SECURITY;
CREATE POLICY app_own_team ON billing.usage_ledger FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_own_team ON billing.usage_hour FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_reads ON billing.usage_ledger FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON billing.usage_hour FOR SELECT TO control_platform USING (true);
GRANT SELECT ON billing.usage_ledger, billing.usage_hour TO control_app, control_platform;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA billing FROM PUBLIC;
GRANT EXECUTE ON FUNCTION billing.prepare_months(), billing.add_usage(jsonb), billing.spent(timestamptz, timestamptz)
  TO ingester;

RESET ROLE;
