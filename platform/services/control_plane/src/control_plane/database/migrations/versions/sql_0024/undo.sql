-- Takes back what the other files did, in the opposite order.
SET CONSTRAINTS ALL IMMEDIATE;
DROP TABLE control.alert_deliveries, control.alert_channels, control.alerts;
SET LOCAL ROLE function_owner;
DROP FUNCTION control.company_limits(uuid), control.limits_of_person(uuid, uuid);
DROP FUNCTION billing.forget_limit_use(), billing.limits_in_use();

-- As in migration 0017.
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
  )
  SELECT count(*) INTO added FROM new_rows;
  RETURN added;
END
$$;

DROP TABLE billing.limit_use;
RESET ROLE;
DROP TABLE control.limits;
