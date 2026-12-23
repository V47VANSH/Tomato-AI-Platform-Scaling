-- Takes back everything the other files did, in the opposite order. Budgets and guardrail policies are lost.

DROP TABLE control.guardrail_policies, control.budgets;
DROP TRIGGER settings_change ON control.users;
DROP TRIGGER settings_change ON control.teams;
DROP TRIGGER settings_change ON control.roles;
DROP TRIGGER settings_change ON control.role_permissions;
DROP TRIGGER settings_change ON control.team_members;
DROP TRIGGER settings_change ON control.api_keys;
DROP TRIGGER settings_change ON control.providers;
DROP TRIGGER settings_change ON control.models;
DROP TRIGGER settings_change ON control.model_prices;
DROP TRIGGER settings_change ON control.routes;
DROP TRIGGER settings_change ON control.route_targets;
SET LOCAL ROLE function_owner;
DROP FUNCTION control.note_settings_change();
RESET ROLE;
DROP TABLE control.settings_version;
