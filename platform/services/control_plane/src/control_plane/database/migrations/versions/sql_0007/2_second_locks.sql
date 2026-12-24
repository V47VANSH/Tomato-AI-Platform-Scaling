-- Rules that our code follows as well. Here they also hold when the code has a mistake.

-- RESTRICTIVE: must be true in addition to the other rules. Without this word it would be one more way to be allowed.

-- A revoked key never works again: for an update it does not exist any more.
CREATE POLICY revoked_is_final ON control.api_keys AS RESTRICTIVE FOR UPDATE TO control_app, control_platform
  USING (revoked_at IS NULL) WITH CHECK (true);

-- Nobody makes a key in the name of somebody else.
CREATE POLICY only_in_your_own_name ON control.api_keys AS RESTRICTIVE FOR INSERT TO control_app, control_platform
  WITH CHECK (owner_user_id IS NULL OR owner_user_id = (SELECT control.current_person()));

-- The default roles are the same for everybody and stay as they are. So far only the teams' own user was kept from
-- changing them.
DROP POLICY platform_changes_its_own ON control.roles;
CREATE POLICY platform_changes_custom_roles ON control.roles TO control_platform
  USING (NOT is_default AND (team_id IS NULL OR team_id = control.platform_team()));

-- "IS NOT DISTINCT FROM": also when both are empty. A permission without a team must belong to a role without a team, and
-- the foreign key cannot check that.
DROP POLICY platform_changes_its_own ON control.role_permissions;
CREATE POLICY platform_changes_custom_roles ON control.role_permissions TO control_platform USING (
  EXISTS (
    SELECT FROM control.roles
    WHERE roles.id = role_id AND roles.team_id IS NOT DISTINCT FROM role_permissions.team_id
      AND NOT roles.is_default AND (roles.team_id IS NULL OR roles.team_id = control.platform_team())
  )
);

-- A team adds a person by their email address, but it cannot see people of other teams. This function tells it the id,
-- and nothing else.
CREATE FUNCTION control.find_person(p_email text) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT id FROM control.users WHERE email = lower(p_email) AND disabled_at IS NULL
$$;
GRANT SELECT (id, email, disabled_at) ON control.users TO function_owner;
CREATE POLICY owner_finds ON control.users FOR SELECT TO function_owner USING (true);
-- Giving a function away needs the right to create in its schema, for this moment only.
GRANT CREATE ON SCHEMA control TO function_owner;
ALTER FUNCTION control.find_person(text) OWNER TO function_owner;
REVOKE CREATE ON SCHEMA control FROM function_owner;

SET LOCAL ROLE function_owner; -- only an owner may give rights
REVOKE ALL ON FUNCTION control.find_person(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.find_person(text) TO control_app;
-- What the console changes from now on, beside what the services could record already.
INSERT INTO audit.allowed_actions (service, kind) VALUES
  ('control_app', 'budget'), ('control_app', 'guardrail'), ('control_app', 'request'),
  ('control_platform', 'budget'), ('control_platform', 'request');
RESET ROLE;
