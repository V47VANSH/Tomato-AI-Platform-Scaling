-- 400 teams with 25 keys each: ten times the number of teams at launch. Team 1001 has the id ending in 1001, and so on.
INSERT INTO control.teams (id, slug, name)
SELECT ('00000000-0000-7000-8000-' || lpad(number::text, 12, '0'))::uuid, 'team-' || number, 'Team ' || number
FROM generate_series(1001, 1400) AS number;

INSERT INTO control.api_keys (team_id, role_id, owner_kind, name, prefix, key_hash, uses, application, environment)
SELECT
  ('00000000-0000-7000-8000-' || lpad((1001 + number % 400)::text, 12, '0'))::uuid,
  (SELECT id FROM control.roles WHERE team_id IS NULL AND name = 'Developer'),
  'application', 'Key ' || number, 'tmt_Load', lpad(number::text, 64, '0'), ARRAY['models'], 'load-test', 'production'
FROM generate_series(1, 10000) AS number;

ANALYZE;
