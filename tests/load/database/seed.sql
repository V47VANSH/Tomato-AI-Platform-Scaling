-- 400 teams with 25 keys each: ten times the number of teams at launch. Team 1001 has the id ending in 1001, and so on.
INSERT INTO control.teams (id, slug, name)
SELECT ('00000000-0000-7000-8000-' || lpad(number::text, 12, '0'))::uuid, 'team-' || number, 'Team ' || number
FROM generate_series(1001, 1400) AS number;

INSERT INTO control.applications (team_id, name) SELECT id, 'load-test' FROM control.teams WHERE slug LIKE 'team-1%';

INSERT INTO control.api_keys (
  team_id, role_id, owner_kind, name, prefix, key_hash, uses, application_id, application, environment
)
SELECT
  applications.team_id, (SELECT id FROM control.roles WHERE team_id IS NULL AND name = 'Developer'),
  'application', 'Key ' || number, 'tmt_Load', lpad(number::text, 64, '0'), ARRAY['models'],
  applications.id, applications.name, 'production'
FROM generate_series(1, 10000) AS number
JOIN control.applications
  ON applications.team_id = ('00000000-0000-7000-8000-' || lpad((1001 + number % 400)::text, 12, '0'))::uuid;

-- What 40 of them used in a month: three models each, every hour. The console adds it up.
INSERT INTO billing.usage_hour
SELECT hour, team.id, model.id, 1200, 900000, 300000, 5000000
FROM generate_series(date_trunc('hour', now(), 'Asia/Kolkata') - interval '30 days', now(), interval '1 hour') AS hour,
  (SELECT id FROM control.teams WHERE slug BETWEEN 'team-1001' AND 'team-1040') AS team,
  (SELECT id FROM control.models ORDER BY alias LIMIT 3) AS model;

ANALYZE;
