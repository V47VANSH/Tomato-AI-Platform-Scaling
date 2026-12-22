-- Takes back everything the other files did, in the opposite order. All data in these tables is lost.

ALTER TABLE control.teams DROP CONSTRAINT teams_default_route_id_fkey;
-- The rules of a table go with it. Rules that look into another table must go before that table.
DROP POLICY app_reads_team_and_self ON control.users;
DROP POLICY app_choosing_a_team ON control.teams;
DROP TABLE control.route_targets, control.routes, control.model_prices, control.models, control.providers;
DROP TABLE control.api_keys, control.team_members, control.role_permissions, control.roles, control.teams, control.users;

DROP FUNCTION control.role_fits_team(uuid, uuid), control.route_fits_team(uuid, uuid);
DROP FUNCTION control.current_team(), control.current_person(), control.platform_team(), control.new_id();
REVOKE USAGE ON SCHEMA control FROM control_app, control_platform, control_snapshot;
