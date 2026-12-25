-- Who may see and change which rows (as in sql_0001/4_row_rules.sql), and who runs the new functions.

ALTER TABLE control.things ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.kept_things ENABLE ROW LEVEL SECURITY;

GRANT SELECT, UPDATE (is_listed) ON control.things TO control_app;
CREATE POLICY app_sees_what_it_knows ON control.things FOR SELECT TO control_app
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));
CREATE POLICY app_shows_its_own ON control.things FOR UPDATE TO control_app
  USING (team_id = (SELECT control.current_team()));

-- It sees the grants that it gave and those that it got, and gives only in its own name.
GRANT SELECT, DELETE, INSERT (thing_id, given_in_team_id, may, to_kind, to_team_id, to_id, given_by, ends_at),
  UPDATE (ends_at, given_by) ON control.grants TO control_app;
CREATE POLICY app_reads ON control.grants FOR SELECT TO control_app USING (
  given_in_team_id = (SELECT control.current_team())
  OR to_team_id = (SELECT control.current_team())
  OR (to_kind = 'everyone' AND (SELECT control.current_team()) IS NOT NULL)
);
CREATE POLICY app_gives ON control.grants FOR INSERT TO control_app WITH CHECK (
  given_in_team_id = (SELECT control.current_team()) AND given_by = (SELECT control.current_person())
  AND control.is_in_team(to_kind, to_team_id, to_id)
);
CREATE POLICY app_changes_the_end ON control.grants FOR UPDATE TO control_app
  USING (given_in_team_id = (SELECT control.current_team()))
  WITH CHECK (given_in_team_id = (SELECT control.current_team()) AND given_by = (SELECT control.current_person()));
CREATE POLICY app_takes_back ON control.grants FOR DELETE TO control_app
  USING (given_in_team_id = (SELECT control.current_team()));

GRANT SELECT, INSERT, DELETE ON control.kept_things TO control_app;
CREATE POLICY app_own_team ON control.kept_things TO control_app USING (team_id = (SELECT control.current_team()));

GRANT UPDATE (is_limited) ON control.applications TO control_app;

-- The Platform team opens a custom model or a shared route when it makes or approves one.
GRANT SELECT, UPDATE (is_listed) ON control.things TO control_platform;
GRANT SELECT, INSERT, DELETE ON control.grants TO control_platform;
GRANT SELECT ON control.kept_things TO control_platform;
CREATE POLICY platform_all ON control.things TO control_platform USING (true);
CREATE POLICY platform_reads ON control.grants FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_gives_its_own ON control.grants TO control_platform
  USING (given_in_team_id = control.platform_team());
CREATE POLICY platform_reads ON control.kept_things FOR SELECT TO control_platform USING (true);

GRANT SELECT ON control.things, control.grants, control.kept_things TO control_snapshot;
CREATE POLICY snapshot_reads ON control.things FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.grants FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.kept_things FOR SELECT TO control_snapshot USING (true);

-- A team saw every approved model and every shared route. Now it sees those that it knows about.
ALTER POLICY app_reads_shared ON control.providers
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));
ALTER POLICY app_reads_shared ON control.models
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));
ALTER POLICY app_reads_shared ON control.model_prices
  USING (model_id IN (SELECT control.known_things((SELECT control.current_team()))));
ALTER POLICY app_reads_shared ON control.routes
  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));
-- Which models are behind a route is nobody's business but its owner's. The Platform team shows it.
ALTER POLICY app_reads_shared ON control.route_targets
  USING (team_id IS NULL AND route_id IN (SELECT control.known_things((SELECT control.current_team()))));

-- The default route of a team can also be one that another team has given to it.
CREATE OR REPLACE FUNCTION control.route_fits_team(wanted_route uuid, team uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT FROM control.routes WHERE id = wanted_route AND (team_id IS NULL OR team_id = team))
    OR EXISTS (SELECT FROM control.opened_things(team) WHERE thing_id = wanted_route)
$$;

DO $$
DECLARE
  settings_table text;
BEGIN
  FOREACH settings_table IN ARRAY ARRAY['things', 'grants', 'kept_things'] LOOP
    EXECUTE format(
      'CREATE CONSTRAINT TRIGGER settings_change AFTER INSERT OR UPDATE OR DELETE ON control.%I
       DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION control.note_settings_change()',
      settings_table
    );
  END LOOP;
END
$$;

-- The functions run with the rights of function_owner, whom nobody can log in as. It may only do what they need.
GRANT SELECT, INSERT, UPDATE, DELETE ON control.things TO function_owner;
GRANT SELECT, INSERT, DELETE ON control.grants TO function_owner;
GRANT SELECT ON control.kept_things, control.applications, control.team_members TO function_owner;
GRANT SELECT (id, slug, name, status, is_platform, is_eval) ON control.teams TO function_owner;
GRANT SELECT (id, team_id, name) ON control.roles TO function_owner;
GRANT SELECT (id, provider_id, enabled) ON control.models TO function_owner;
GRANT SELECT (route_id, model_id) ON control.route_targets TO function_owner;
GRANT SELECT (display_name) ON control.users TO function_owner;
CREATE POLICY owner_all ON control.things TO function_owner USING (true);
CREATE POLICY owner_all ON control.grants TO function_owner USING (true);
CREATE POLICY owner_reads ON control.kept_things FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.applications FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.team_members FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.teams FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.roles FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.models FOR SELECT TO function_owner USING (true);
CREATE POLICY owner_reads ON control.route_targets FOR SELECT TO function_owner USING (true);
GRANT EXECUTE ON FUNCTION control.platform_team(), control.new_id() TO function_owner;

GRANT CREATE ON SCHEMA control TO function_owner; -- giving a function away needs this right, for this moment only
ALTER FUNCTION control.keep_provider() OWNER TO function_owner;
ALTER FUNCTION control.keep_model() OWNER TO function_owner;
ALTER FUNCTION control.keep_route() OWNER TO function_owner;
ALTER FUNCTION control.keep_route_targets() OWNER TO function_owner;
ALTER FUNCTION control.forget_thing() OWNER TO function_owner;
ALTER FUNCTION control.forget_grants_of_a_member() OWNER TO function_owner;
ALTER FUNCTION control.forget_grants_of_a_role() OWNER TO function_owner;
ALTER FUNCTION control.known_things(uuid) OWNER TO function_owner;
ALTER FUNCTION control.opened_things(uuid, uuid, uuid, uuid, uuid) OWNER TO function_owner;
ALTER FUNCTION control.usable_things(uuid, uuid, uuid, uuid, uuid) OWNER TO function_owner;
ALTER FUNCTION control.is_in_team(text, uuid, uuid) OWNER TO function_owner;
ALTER FUNCTION control.name_of(text, uuid) OWNER TO function_owner;
ALTER FUNCTION control.names_of_teams() OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;

SET LOCAL ROLE function_owner; -- only an owner may give rights
REVOKE ALL ON FUNCTION control.keep_provider(), control.keep_model(), control.keep_route(),
  control.keep_route_targets(), control.forget_thing(), control.forget_grants_of_a_member(),
  control.forget_grants_of_a_role(), control.known_things(uuid),
  control.opened_things(uuid, uuid, uuid, uuid, uuid), control.usable_things(uuid, uuid, uuid, uuid, uuid),
  control.is_in_team(text, uuid, uuid), control.name_of(text, uuid), control.names_of_teams() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.known_things(uuid), control.opened_things(uuid, uuid, uuid, uuid, uuid),
  control.usable_things(uuid, uuid, uuid, uuid, uuid) TO control_app, control_platform, control_snapshot;
GRANT EXECUTE ON FUNCTION control.is_in_team(text, uuid, uuid), control.name_of(text, uuid), control.names_of_teams()
  TO control_app, control_platform;
INSERT INTO audit.allowed_actions (service, kind) VALUES ('control_app', 'access'), ('control_platform', 'access');
RESET ROLE;
