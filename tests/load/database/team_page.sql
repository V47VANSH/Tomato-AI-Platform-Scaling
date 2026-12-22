-- A team opens its page of keys. The row rules choose the rows; the query itself does not filter.
\set team random(1001, 1400)
BEGIN;
SELECT set_config('app.team', '00000000-0000-7000-8000-' || lpad(:team::text, 12, '0'), true);
SELECT id, name, prefix, created_at FROM control.api_keys;
COMMIT;
