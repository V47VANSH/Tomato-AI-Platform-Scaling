-- A team that has an admin always keeps one who can sign in (docs/decisions/0015). Our code asks first and explains it
-- better. Only this lock also holds when two admins remove each other at the same moment.

-- The Platform team has an Admin role of its own. The shared one gives no right over the platform, so it does not count there.
CREATE FUNCTION control.is_admin_role(p_role uuid, p_team uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT FROM control.roles
    WHERE id = p_role AND name = 'Admin'
      AND team_id IS NOT DISTINCT FROM (CASE WHEN p_team = control.platform_team() THEN p_team END)
  )
$$;

CREATE FUNCTION control.check_an_admin_stays(p_team uuid) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  -- One change at a time for each team, until its transaction ends. Otherwise each of two admins who remove each other
  -- would still see the other one.
  PERFORM pg_advisory_xact_lock(hashtextextended('the admins of ' || p_team::text, 0));
  IF EXISTS (SELECT FROM control.teams WHERE id = p_team AND status = 'active') AND NOT EXISTS (
    SELECT FROM control.team_members AS members
    JOIN control.users ON users.id = members.user_id
    WHERE members.team_id = p_team AND users.disabled_at IS NULL AND control.is_admin_role(members.role_id, p_team)
  ) THEN
    RAISE EXCEPTION 'the team % would be left without an admin', p_team USING ERRCODE = 'TM001'; -- a code of our own
  END IF;
END
$$;

CREATE FUNCTION control.note_lost_admin() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF control.is_admin_role(OLD.role_id, OLD.team_id) THEN
    PERFORM control.check_an_admin_stays(OLD.team_id);
  END IF;
  RETURN NULL;
END
$$;

-- Whoever cannot sign in is no admin, so disabling an account counts like leaving all its teams.
CREATE FUNCTION control.note_disabled_person() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  team uuid;
BEGIN
  FOR team IN
    SELECT team_id FROM control.team_members
    WHERE user_id = NEW.id AND control.is_admin_role(role_id, team_id)
    ORDER BY team_id -- always in the same order, so that two of these never wait for each other in a circle
  LOOP
    PERFORM control.check_an_admin_stays(team);
  END LOOP;
  RETURN NULL;
END
$$;

REVOKE ALL ON FUNCTION control.is_admin_role(uuid, uuid), control.check_an_admin_stays(uuid), control.note_lost_admin(),
  control.note_disabled_person() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.is_admin_role(uuid, uuid), control.check_an_admin_stays(uuid)
  TO control_app, control_platform;

CREATE TRIGGER an_admin_stays AFTER DELETE OR UPDATE OF role_id ON control.team_members
  FOR EACH ROW EXECUTE FUNCTION control.note_lost_admin();
CREATE TRIGGER an_admin_stays AFTER UPDATE OF disabled_at ON control.users
  FOR EACH ROW WHEN (OLD.disabled_at IS NULL AND NEW.disabled_at IS NOT NULL)
  EXECUTE FUNCTION control.note_disabled_person();
