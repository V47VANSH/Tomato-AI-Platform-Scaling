-- Usually a whole day of texts is dropped after seven days. A team that wants fewer has its rows deleted one by one. The
-- control plane calls this each hour, because only its database knows what the teams have chosen.
SET LOCAL ROLE function_owner; -- it owns all of telemetry
CREATE FUNCTION telemetry.forget_texts(p_team uuid, p_days integer) RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  WITH gone AS (
    DELETE FROM telemetry.trace_bodies
    WHERE team_id = p_team AND started_at < now() - make_interval(days => p_days)
    RETURNING 1
  )
  SELECT count(*) FROM gone
$$;
REVOKE ALL ON FUNCTION telemetry.forget_texts(uuid, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION telemetry.forget_texts(uuid, integer) TO control_platform;
RESET ROLE;
