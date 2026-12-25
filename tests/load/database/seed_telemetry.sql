-- The same 40 teams in the database of the traces: a month by hour, and the 200,000 requests of the last 22 hours.
INSERT INTO telemetry.traffic_hour
SELECT hour, ('00000000-0000-7000-8000-' || lpad(team::text, 12, '0'))::uuid, 'default', model, 1200, 12, 100, 6,
  array_fill(0::bigint, ARRAY[8]) || array_fill(100::bigint, ARRAY[12]) || array_fill(0::bigint, ARRAY[7])
FROM generate_series(date_trunc('hour', now(), 'Asia/Kolkata') - interval '30 days', now(), interval '1 hour') AS hour,
  generate_series(1001, 1040) AS team, unnest(ARRAY['mock-a-ok', 'mock-b-ok', 'mock-ok']) AS model;

-- A new database has room from today on, and some of these requests are from yesterday.
SELECT telemetry.add_day('traces', (now() AT TIME ZONE 'UTC')::date - 1);
INSERT INTO telemetry.traces
SELECT gen_random_uuid(), NULL, NULL, ('00000000-0000-7000-8000-' || lpad((1001 + number % 40)::text, 12, '0'))::uuid,
  NULL, 'application', gen_random_uuid(), NULL, NULL, 'chat', 'production', 'live', 'default', 'fastest', 'auto',
  'mock-a', 'mock-a-ok', NULL, 200, CASE WHEN number % 1000 < 40 THEN 'stream_broken' END, true,
  'miss', 0, '[]', 700, 300, 5000, 3, 200, 900, now() - number * interval '0.4 seconds'
FROM generate_series(1, 200000) AS number;

ANALYZE;
