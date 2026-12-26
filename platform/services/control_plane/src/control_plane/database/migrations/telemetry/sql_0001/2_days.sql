-- The parts of the tables, one for each day.

CREATE FUNCTION telemetry.keep_traces() RETURNS interval
LANGUAGE sql IMMUTABLE AS $$ SELECT interval '90 days' $$;

CREATE FUNCTION telemetry.keep_bodies() RETURNS interval
LANGUAGE sql IMMUTABLE AS $$ SELECT interval '7 days' $$;

-- Creates the part of one table for one day, if it is missing.
CREATE FUNCTION telemetry.add_day(p_table text, p_day date) RETURNS void
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  part text := p_table || '_' || to_char(p_day, 'YYYY_MM_DD');
BEGIN
  IF to_regclass('telemetry.' || part) IS NOT NULL THEN
    RETURN;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('telemetry.add_day', 0)); -- two ingesters may both find it missing
  EXECUTE format(
    'CREATE TABLE IF NOT EXISTS telemetry.%I PARTITION OF telemetry.%I FOR VALUES FROM (%L) TO (%L)',
    part, p_table, p_day::timestamp AT TIME ZONE 'UTC', (p_day + 1)::timestamp AT TIME ZONE 'UTC'
  );
  -- The rules of the table do not count for whoever asks a part of it directly. Without rules of its own, nobody can.
  EXECUTE format('ALTER TABLE telemetry.%I ENABLE ROW LEVEL SECURITY', part);
END
$$;

-- Drops the parts of one table whose last moment is older than p_keep. Returns how many.
CREATE FUNCTION telemetry.drop_old_days(p_table text, p_keep interval) RETURNS integer
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  part text;
  dropped integer := 0;
BEGIN
  FOR part IN
    SELECT child.relname
    FROM pg_inherits
    JOIN pg_class AS child ON child.oid = inhrelid
    WHERE inhparent = to_regclass('telemetry.' || p_table)
    ORDER BY child.relname
  LOOP
    -- Not in the WHERE above: Postgres chooses the order there, and could look for a day in the name of any other table.
    IF to_date(right(part, 10), 'YYYY_MM_DD') + 1 <= ((now() - p_keep) AT TIME ZONE 'UTC')::date THEN
      EXECUTE format('DROP TABLE telemetry.%I', part);
      dropped := dropped + 1;
    END IF;
  END LOOP;
  RETURN dropped;
END
$$;

-- Creates the parts for today and the next seven days, and drops what is too old. The ingester calls it every hour.
CREATE FUNCTION telemetry.prepare_days() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT telemetry.add_day(name, (now() AT TIME ZONE 'UTC')::date + ahead)
  FROM unnest(ARRAY['traces', 'trace_attempts', 'trace_bodies']) AS name, generate_series(0, 7) AS ahead;
  SELECT telemetry.drop_old_days('traces', telemetry.keep_traces()),
    telemetry.drop_old_days('trace_attempts', telemetry.keep_traces()),
    telemetry.drop_old_days('trace_bodies', telemetry.keep_bodies());
$$;

-- For how many days after today everything is prepared. Below 2, somebody should look (docs/operations-v3.md).
CREATE FUNCTION telemetry.days_ready() RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT count(*)::integer
  FROM generate_series(1, 30) AS ahead
  WHERE to_regclass('telemetry.traces_' || to_char((now() AT TIME ZONE 'UTC')::date + ahead, 'YYYY_MM_DD')) IS NOT NULL
$$;
