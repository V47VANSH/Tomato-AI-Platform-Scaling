-- Who used what: one summary for the numbers by model, route, tool, application, agent and person, and for the question
-- which access nobody uses. Kept for good, because it is small: a team of 20 people makes a few hundred rows a day.
SET LOCAL ROLE function_owner; -- it owns all of telemetry
CREATE TABLE telemetry.use_hour (
  hour timestamptz NOT NULL, -- the hours of India, as in traffic_hour
  team_id uuid NOT NULL,
  is_tool boolean NOT NULL,
  route text NOT NULL, -- of a tool: its server
  thing text NOT NULL, -- the model that answered, or the tool. '' when no model answered
  application text NOT NULL,
  agent_id uuid,
  person_id uuid, -- whoever asked, or for whom an agent worked
  requests bigint NOT NULL,
  refused bigint NOT NULL, -- by us, or because the question was wrong
  failed bigint NOT NULL,
  input_tokens bigint NOT NULL,
  output_tokens bigint NOT NULL,
  cost_micro_inr bigint NOT NULL,
  together_ms double precision NOT NULL, -- divided by the requests, this is how long one takes
  last_at timestamptz NOT NULL,
  UNIQUE NULLS NOT DISTINCT (hour, team_id, is_tool, route, thing, application, agent_id, person_id)
);
CREATE INDEX use_hour_by_team ON telemetry.use_hour (team_id, hour);

ALTER TABLE telemetry.use_hour ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON telemetry.use_hour TO control_app, control_platform;
CREATE POLICY app_own_team ON telemetry.use_hour FOR SELECT TO control_app
  USING (team_id = (SELECT telemetry.current_team()));
CREATE POLICY platform_reads ON telemetry.use_hour FOR SELECT TO control_platform USING (true);

-- Runs once for each group of new traces. A trace that was there already is not among them, so nothing counts twice.
CREATE FUNCTION telemetry.count_use() RETURNS trigger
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
  FROM new_traces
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
REVOKE ALL ON FUNCTION telemetry.count_use() FROM PUBLIC;
CREATE TRIGGER count_use AFTER INSERT ON telemetry.traces
  REFERENCING NEW TABLE AS new_traces FOR EACH STATEMENT EXECUTE FUNCTION telemetry.count_use();
RESET ROLE;
