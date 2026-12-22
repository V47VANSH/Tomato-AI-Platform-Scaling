-- The same page, read by the owner of the table, whom no rule limits. The query filters by itself.
-- The difference to team_page.sql is what the second lock costs.
\set team random(1001, 1400)
BEGIN;
SELECT set_config('app.team', '00000000-0000-7000-8000-' || lpad(:team::text, 12, '0'), true);
SELECT id, name, prefix, created_at FROM control.api_keys
WHERE team_id = ('00000000-0000-7000-8000-' || lpad(:team::text, 12, '0'))::uuid;
COMMIT;
