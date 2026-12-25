SET CONSTRAINTS ALL IMMEDIATE; -- Postgres refuses to change a table that still has something to check
SET LOCAL ROLE function_owner;
DROP FUNCTION cache.forget_old(integer), control.cache_seconds(uuid);
RESET ROLE;
DROP TABLE cache.entries, control.cache_policies;
REVOKE SELECT (text_days) ON control.teams FROM function_owner;
REVOKE EXECUTE ON FUNCTION control.current_team() FROM gateway;
REVOKE USAGE ON SCHEMA cache FROM gateway, control_app, control_platform, function_owner;
REVOKE USAGE ON SCHEMA control FROM gateway;
