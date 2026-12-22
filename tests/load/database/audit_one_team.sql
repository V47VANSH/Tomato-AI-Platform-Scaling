-- All changes in one team. Each entry holds the hash of the one before it, so they must wait for each other.
\set team 1001
BEGIN;
SELECT set_config('app.team', '00000000-0000-7000-8000-' || lpad(:team::text, 12, '0'), true);
SELECT audit.append('key.created', ('00000000-0000-7000-8000-' || lpad(:team::text, 12, '0'))::uuid,
  'person', 'load-test', 'api_keys', 'a-key', p_after => '{"name": "a key"}');
COMMIT;
