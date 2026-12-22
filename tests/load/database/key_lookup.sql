-- The gateway met a key it does not know and asks the control plane.
\set key random(1, 10000)
SELECT id, team_id, role_id, uses, rpm_limit FROM control.api_keys WHERE key_hash = lpad(:key::text, 64, '0');
