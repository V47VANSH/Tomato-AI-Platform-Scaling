-- Who may see and change which rows. The application filters by team as well; this is the second lock.
--
-- GRANT says which tables a database user may touch, and how. A POLICY then says which rows of them. Once row-level
-- security is on, a row that no policy allows does not exist for that user. Policies for the same user add up.

-- The team and the person of the current transaction. A service sets them at its start:
--   SELECT set_config('app.team', '<team id>', true)     true: only for this transaction
-- Nothing set gives NULL, and comparing with NULL is never true. So a forgotten team shows nothing.
CREATE FUNCTION control.current_team() RETURNS uuid
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.team', true), '')::uuid $$;

CREATE FUNCTION control.current_person() RETURNS uuid
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.person', true), '')::uuid $$;

-- A team may use its own roles and routes and the shared ones, but not those of another team.
CREATE FUNCTION control.role_fits_team(wanted_role uuid, team uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT FROM control.roles WHERE id = wanted_role AND (team_id IS NULL OR team_id = team))
$$;

CREATE FUNCTION control.route_fits_team(wanted_route uuid, team uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT FROM control.routes WHERE id = wanted_route AND (team_id IS NULL OR team_id = team))
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA control FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA control TO control_app, control_platform;
GRANT USAGE ON SCHEMA control TO control_app, control_platform, control_snapshot;

ALTER TABLE control.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.teams ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.team_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.api_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.providers ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.models ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.model_prices ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.routes ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.route_targets ENABLE ROW LEVEL SECURITY;

-- ---------------------------------------------------------------------------------------------------------------------
-- control_app: the pages of one team.
-- "(SELECT control.current_team())" and not only the function, so that it is worked out once and not for every row.
-- ---------------------------------------------------------------------------------------------------------------------

GRANT SELECT ON control.users TO control_app;
CREATE POLICY app_reads_team_and_self ON control.users FOR SELECT TO control_app USING (
  id = (SELECT control.current_person())
  OR id IN (SELECT user_id FROM control.team_members WHERE team_id = (SELECT control.current_team()))
);

GRANT SELECT, UPDATE (name, default_route_id, release_needs_approval) ON control.teams TO control_app;
CREATE POLICY app_own_team ON control.teams TO control_app
  USING (id = (SELECT control.current_team()))
  WITH CHECK (
    id = (SELECT control.current_team())
    AND (default_route_id IS NULL OR control.route_fits_team(default_route_id, id))
  );

GRANT SELECT, INSERT, DELETE, UPDATE (role_id) ON control.team_members TO control_app;
CREATE POLICY app_own_team ON control.team_members TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (team_id = (SELECT control.current_team()) AND control.role_fits_team(role_id, team_id));

-- After signing in, a person has not chosen a team yet. Then, and only then, they see their own memberships and the
-- teams these belong to.
CREATE POLICY app_choosing_a_team ON control.team_members FOR SELECT TO control_app
  USING ((SELECT control.current_team()) IS NULL AND user_id = (SELECT control.current_person()));
CREATE POLICY app_choosing_a_team ON control.teams FOR SELECT TO control_app USING (
  (SELECT control.current_team()) IS NULL
  AND id IN (SELECT team_id FROM control.team_members WHERE user_id = (SELECT control.current_person()))
);

GRANT SELECT, INSERT, UPDATE (name, rpm_limit, revoked_at) ON control.api_keys TO control_app;
CREATE POLICY app_own_team ON control.api_keys TO control_app
  USING (team_id = (SELECT control.current_team()))
  WITH CHECK (
    team_id = (SELECT control.current_team())
    AND (role_id IS NULL OR control.role_fits_team(role_id, team_id))
  );

GRANT SELECT, INSERT, DELETE, UPDATE (name) ON control.roles TO control_app;
GRANT SELECT, INSERT, DELETE ON control.role_permissions TO control_app;
GRANT SELECT, INSERT, DELETE, UPDATE (name, strategy, is_personal, shadow_model_id, shadow_percent)
  ON control.routes TO control_app;
GRANT SELECT, INSERT, DELETE, UPDATE (position, weight) ON control.route_targets TO control_app;
CREATE POLICY app_own_team ON control.roles FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_own_team ON control.role_permissions FOR SELECT TO control_app
  USING (team_id = (SELECT control.current_team()));
-- Default roles are never changed here. The Platform team's own ones would otherwise be open to its team pages.
CREATE POLICY app_changes_custom_roles ON control.roles TO control_app
  USING (team_id = (SELECT control.current_team()) AND NOT is_default);
CREATE POLICY app_changes_custom_roles ON control.role_permissions TO control_app USING (
  team_id = (SELECT control.current_team())
  AND EXISTS (SELECT FROM control.roles WHERE id = role_id AND NOT is_default)
);
CREATE POLICY app_own_team ON control.routes TO control_app USING (team_id = (SELECT control.current_team()));
CREATE POLICY app_own_team ON control.route_targets TO control_app USING (team_id = (SELECT control.current_team()));

-- Shared rows can be read by every team and changed by none.
CREATE POLICY app_reads_shared ON control.roles FOR SELECT TO control_app
  USING (team_id IS NULL AND (SELECT control.current_team()) IS NOT NULL);
CREATE POLICY app_reads_shared ON control.role_permissions FOR SELECT TO control_app
  USING (team_id IS NULL AND (SELECT control.current_team()) IS NOT NULL);
CREATE POLICY app_reads_shared ON control.routes FOR SELECT TO control_app
  USING (team_id IS NULL AND (SELECT control.current_team()) IS NOT NULL);
CREATE POLICY app_reads_shared ON control.route_targets FOR SELECT TO control_app
  USING (team_id IS NULL AND (SELECT control.current_team()) IS NOT NULL);

-- A team does not see where a provider is reached or with which credential.
GRANT SELECT (id, name, kind, is_custom, is_test, enabled) ON control.providers TO control_app;
GRANT SELECT ON control.models, control.model_prices TO control_app;
CREATE POLICY app_reads_shared ON control.providers FOR SELECT TO control_app
  USING ((SELECT control.current_team()) IS NOT NULL);
CREATE POLICY app_reads_shared ON control.models FOR SELECT TO control_app
  USING ((SELECT control.current_team()) IS NOT NULL);
CREATE POLICY app_reads_shared ON control.model_prices FOR SELECT TO control_app
  USING ((SELECT control.current_team()) IS NOT NULL);

-- ---------------------------------------------------------------------------------------------------------------------
-- control_platform: used only after the Platform role was checked. It sees all teams, but changes only what belongs to
-- the platform: teams, people, keys, providers, and the roles and routes that are shared or its own.
-- Nothing here can be deleted that has a history: teams, users, keys, providers, models and prices.
-- ---------------------------------------------------------------------------------------------------------------------

GRANT SELECT, INSERT, UPDATE ON control.users, control.providers, control.models TO control_platform;
GRANT SELECT, INSERT, UPDATE (slug, name, default_route_id, status, release_needs_approval) ON control.teams TO control_platform;
GRANT SELECT, INSERT, DELETE, UPDATE (role_id) ON control.team_members TO control_platform;
GRANT SELECT, INSERT, UPDATE (name, rpm_limit, revoked_at) ON control.api_keys TO control_platform;
GRANT SELECT, INSERT ON control.model_prices TO control_platform;
GRANT SELECT, INSERT, DELETE, UPDATE (name) ON control.roles TO control_platform;
GRANT SELECT, INSERT, DELETE ON control.role_permissions TO control_platform;
GRANT SELECT, INSERT, DELETE, UPDATE (name, strategy, is_personal, shadow_model_id, shadow_percent)
  ON control.routes TO control_platform;
GRANT SELECT, INSERT, DELETE, UPDATE (position, weight) ON control.route_targets TO control_platform;

CREATE POLICY platform_all ON control.users TO control_platform USING (true);
CREATE POLICY platform_all ON control.providers TO control_platform USING (true);
CREATE POLICY platform_all ON control.models TO control_platform USING (true);
CREATE POLICY platform_all ON control.model_prices TO control_platform USING (true);
CREATE POLICY platform_all ON control.teams TO control_platform USING (true)
  WITH CHECK (default_route_id IS NULL OR control.route_fits_team(default_route_id, id));
CREATE POLICY platform_all ON control.team_members TO control_platform USING (true)
  WITH CHECK (control.role_fits_team(role_id, team_id));
CREATE POLICY platform_all ON control.api_keys TO control_platform USING (true)
  WITH CHECK (role_id IS NULL OR control.role_fits_team(role_id, team_id));

CREATE POLICY platform_reads ON control.roles FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.role_permissions FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.routes FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_reads ON control.route_targets FOR SELECT TO control_platform USING (true);
CREATE POLICY platform_changes_its_own ON control.roles TO control_platform
  USING (team_id IS NULL OR team_id = control.platform_team());
CREATE POLICY platform_changes_its_own ON control.routes TO control_platform
  USING (team_id IS NULL OR team_id = control.platform_team());

-- A child without a team must belong to a parent without a team. The foreign key cannot check that, because it ignores
-- rows in which one of its columns is empty.
CREATE POLICY platform_changes_its_own ON control.role_permissions TO control_platform
  USING (team_id IS NULL OR team_id = control.platform_team())
  WITH CHECK (
    team_id = control.platform_team()
    OR (team_id IS NULL AND EXISTS (SELECT FROM control.roles WHERE id = role_id AND roles.team_id IS NULL))
  );
CREATE POLICY platform_changes_its_own ON control.route_targets TO control_platform
  USING (team_id IS NULL OR team_id = control.platform_team())
  WITH CHECK (
    team_id = control.platform_team()
    OR (team_id IS NULL AND EXISTS (SELECT FROM control.routes WHERE id = route_id AND routes.team_id IS NULL))
  );

-- ---------------------------------------------------------------------------------------------------------------------
-- control_snapshot: prepares the gateway's settings and looks up an unknown key. All teams, reading only.
-- ---------------------------------------------------------------------------------------------------------------------

GRANT SELECT ON control.users, control.teams, control.roles, control.role_permissions, control.team_members,
  control.api_keys, control.providers, control.models, control.model_prices, control.routes, control.route_targets
  TO control_snapshot;
CREATE POLICY snapshot_reads ON control.users FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.teams FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.roles FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.role_permissions FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.team_members FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.api_keys FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.providers FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.models FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.model_prices FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.routes FOR SELECT TO control_snapshot USING (true);
CREATE POLICY snapshot_reads ON control.route_targets FOR SELECT TO control_snapshot USING (true);
