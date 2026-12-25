-- Who may see and change which rows (as in sql_0001/4_row_rules.sql).
ALTER TABLE control.cache_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE cache.entries ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT, UPDATE (enabled, similarity_threshold, ttl_seconds) ON control.cache_policies TO control_app;
GRANT SELECT, INSERT ON control.cache_policies TO control_platform; -- the test hook switches the cache on for its teams
GRANT SELECT ON control.cache_policies TO control_snapshot, function_owner;
CREATE POLICY app_own_team ON control.cache_policies TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_all ON control.cache_policies TO control_platform USING (true);
CREATE POLICY snapshot_reads ON control.cache_policies FOR SELECT TO control_snapshot USING (true);
CREATE POLICY functions_read ON control.cache_policies FOR SELECT TO function_owner USING (true);

GRANT SELECT (text_days) ON control.teams TO function_owner;

-- The gateway works for one team at a time, and says which one. It has no other right in this database.
GRANT USAGE ON SCHEMA control, cache TO gateway;
GRANT EXECUTE ON FUNCTION control.current_team() TO gateway;
GRANT SELECT, INSERT, UPDATE ON cache.entries TO gateway;
CREATE POLICY one_team ON cache.entries TO gateway USING (team_id = (SELECT control.current_team()));

-- The console counts and empties. It cannot read a question or an answer here: that right belongs to the traces.
GRANT USAGE ON SCHEMA cache TO control_app, control_platform, function_owner;
GRANT SELECT (team_id, created_at) ON cache.entries TO control_app, control_platform;
GRANT DELETE ON cache.entries TO control_app;
CREATE POLICY app_own_team ON cache.entries TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY platform_counts ON cache.entries FOR SELECT TO control_platform USING (true);

GRANT SELECT, DELETE ON cache.entries TO function_owner;
CREATE POLICY functions_forget ON cache.entries TO function_owner USING (true);

GRANT CREATE ON SCHEMA control, cache TO function_owner;
SET LOCAL ROLE function_owner;

-- How long answers of a team are kept. 0: not at all, because its cache is off, or because it keeps no texts.
CREATE FUNCTION control.cache_seconds(p_team uuid) RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT coalesce((
    SELECT least(ttl_seconds, text_days * 86400)
    FROM control.cache_policies JOIN control.teams ON teams.id = team_id
    WHERE team_id = p_team AND enabled AND status = 'active'
  ), 0)
$$;

-- Deletes what is too old, and the oldest where there are too many: a search compares a question with all in its place.
-- A gateway calls this each minute. If another one does so at this moment, there is nothing left to do.
CREATE FUNCTION cache.forget_old(p_most integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF NOT pg_try_advisory_xact_lock(hashtextextended('cache.forget_old', 0)) THEN
    RETURN;
  END IF;
  DELETE FROM cache.entries USING (
    SELECT team_id AS id, control.cache_seconds(team_id) AS seconds FROM cache.entries GROUP BY team_id
  ) AS teams
  WHERE team_id = teams.id AND created_at <= now() - make_interval(secs => teams.seconds);

  DELETE FROM cache.entries USING (
    SELECT team_id AS id, place AS full_place, (array_agg(created_at ORDER BY created_at DESC))[p_most] AS last_kept
    FROM cache.entries GROUP BY team_id, place HAVING count(*) > p_most
  ) AS places
  WHERE team_id = places.id AND place = places.full_place AND created_at < places.last_kept;
END
$$;

REVOKE ALL ON FUNCTION control.cache_seconds(uuid), cache.forget_old(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.cache_seconds(uuid) TO control_snapshot;
GRANT EXECUTE ON FUNCTION cache.forget_old(integer) TO gateway;
RESET ROLE;
REVOKE CREATE ON SCHEMA control, cache FROM function_owner;
