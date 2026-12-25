-- Takes back everything the other files did, in the opposite order. All access lists are lost, and every team can use
-- every approved model again, as before.

UPDATE control.role_permissions SET permission = 'role_access.manage' WHERE permission = 'access.manage';
SET CONSTRAINTS ALL IMMEDIATE;

DELETE FROM control.change_requests WHERE kind = 'access';
ALTER POLICY app_withdraws ON control.change_requests WITH CHECK (status = 'withdrawn');
DROP POLICY app_decides ON control.change_requests;
ALTER POLICY app_asks ON control.change_requests WITH CHECK (
  kind = 'budget_cap' AND team_id = (SELECT control.current_team())
  AND requested_by = (SELECT control.current_person())
);
ALTER POLICY app_reads ON control.change_requests USING (team_id = (SELECT control.current_team()));
REVOKE UPDATE (decided_by, reason) ON control.change_requests FROM control_app;
ALTER TABLE control.change_requests
  DROP COLUMN decided_in_team_id, -- and with it the rule and the index
  DROP CONSTRAINT change_requests_kind_check,
  ADD CONSTRAINT change_requests_kind_check CHECK (kind IN ('budget_cap', 'endpoint'));

CREATE OR REPLACE FUNCTION control.route_fits_team(wanted_route uuid, team uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT FROM control.routes WHERE id = wanted_route AND (team_id IS NULL OR team_id = team))
$$;
ALTER POLICY app_reads_shared ON control.route_targets
  USING (team_id IS NULL AND (SELECT control.current_team()) IS NOT NULL);
ALTER POLICY app_reads_shared ON control.routes
  USING (team_id IS NULL AND (SELECT control.current_team()) IS NOT NULL);
ALTER POLICY app_reads_shared ON control.model_prices USING ((SELECT control.current_team()) IS NOT NULL);
ALTER POLICY app_reads_shared ON control.models USING ((SELECT control.current_team()) IS NOT NULL);
ALTER POLICY app_reads_shared ON control.providers USING (
  CASE WHEN is_approved THEN (SELECT control.current_team()) IS NOT NULL
  ELSE (SELECT control.current_team()) = control.platform_team() END
);

DROP TRIGGER loses_access ON control.roles;
DROP TRIGGER loses_access ON control.team_members;
DROP TRIGGER is_no_thing_any_more ON control.routes;
DROP TRIGGER is_a_thing ON control.route_targets;
DROP TRIGGER is_a_thing ON control.routes;
DROP TRIGGER is_a_thing ON control.models;
DROP TRIGGER is_a_thing ON control.providers;
DROP TABLE control.kept_things, control.grants, control.things;
ALTER TABLE control.applications DROP COLUMN is_limited;
SET LOCAL ROLE function_owner;
DELETE FROM audit.allowed_actions WHERE kind = 'access';
DROP FUNCTION control.names_of_teams(), control.name_of(text, uuid), control.is_in_team(text, uuid, uuid),
  control.usable_things(uuid, uuid, uuid, uuid, uuid), control.opened_things(uuid, uuid, uuid, uuid, uuid),
  control.known_things(uuid), control.forget_grants_of_a_role(), control.forget_grants_of_a_member(),
  control.forget_thing(), control.keep_route_targets(), control.keep_route(), control.keep_model(), control.keep_provider();
RESET ROLE;

DROP POLICY owner_reads ON control.route_targets;
DROP POLICY owner_reads ON control.models;
DROP POLICY owner_reads ON control.roles;
DROP POLICY owner_reads ON control.teams;
DROP POLICY owner_reads ON control.team_members;
DROP POLICY owner_reads ON control.applications;
REVOKE EXECUTE ON FUNCTION control.platform_team(), control.new_id() FROM function_owner;
REVOKE SELECT (display_name) ON control.users FROM function_owner;
REVOKE SELECT (route_id, model_id) ON control.route_targets FROM function_owner;
REVOKE SELECT (id, provider_id, enabled) ON control.models FROM function_owner;
REVOKE SELECT (id, team_id, name) ON control.roles FROM function_owner;
REVOKE SELECT (id, slug, name, status, is_platform, is_eval) ON control.teams FROM function_owner;
REVOKE SELECT ON control.applications, control.team_members FROM function_owner;
