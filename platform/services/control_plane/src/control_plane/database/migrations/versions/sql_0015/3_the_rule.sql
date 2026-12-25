-- May this caller use that thing? The answer is here and nowhere else: the console, the settings of the gateways and
-- the search in documents all ask these functions (docs/decisions/0041).
--
-- A caller is a team and, inside it, a role and one of: a person, an application, an agent. An empty "ends_at" in an
-- answer means that it does not end.

-- What a team knows about: its own things, those that somebody has given to it or to one of its people, and those that
-- others show. That says nothing about who may use them. Whoever knows a thing also knows the name of its box.
CREATE FUNCTION control.known_things(p_team uuid) RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  WITH known AS (
    SELECT id, box_id FROM control.things WHERE team_id = p_team
    UNION
    SELECT things.id, things.box_id
    FROM control.grants
    JOIN control.things ON (things.id = grants.thing_id OR things.box_id = grants.thing_id)
      AND things.team_id = grants.given_in_team_id
    WHERE p_team IS NOT NULL AND things.is_approved AND NOT things.is_test
      AND (grants.to_kind = 'everyone' OR grants.to_team_id = p_team)
    UNION
    SELECT id, box_id FROM control.things WHERE p_team IS NOT NULL AND is_listed AND is_approved AND NOT is_test
    UNION
    SELECT id, box_id FROM control.things
    WHERE is_test AND EXISTS (SELECT FROM control.teams WHERE id = p_team AND is_eval)
  )
  SELECT id FROM known UNION SELECT box_id FROM known WHERE box_id IS NOT NULL
$$;

-- Step 1. What the owners have opened for this caller. With nothing but a team: what the team as a whole has got. Not
-- even with a team: what everybody has.
CREATE FUNCTION control.opened_things(
  p_team uuid, p_role uuid DEFAULT NULL, p_person uuid DEFAULT NULL, p_application uuid DEFAULT NULL,
  p_agent uuid DEFAULT NULL
) RETURNS TABLE (thing_id uuid, ends_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  -- A second lock: a page of one team cannot ask about another one, not even by mistake.
  IF session_user = 'control_app' AND p_team IS DISTINCT FROM control.current_team() THEN
    RAISE EXCEPTION 'a team can only ask about itself' USING ERRCODE = 'insufficient_privilege';
  END IF;

  RETURN QUERY
  WITH found AS (
    SELECT things.id, things.is_on, things.is_test, 'infinity'::timestamptz AS until
    FROM control.things WHERE things.team_id = p_team
    UNION ALL
    SELECT things.id, things.is_on, things.is_test, coalesce(grants.ends_at, 'infinity')
    FROM control.grants
    JOIN control.things ON (things.id = grants.thing_id OR things.box_id = grants.thing_id)
      AND things.team_id = grants.given_in_team_id
    WHERE things.is_approved AND grants.may = 'use' AND (grants.ends_at IS NULL OR grants.ends_at > now())
      AND (grants.to_kind = 'everyone' OR (grants.to_team_id = p_team AND (
        grants.to_kind = 'team' OR grants.to_id = CASE grants.to_kind
          WHEN 'role' THEN p_role WHEN 'person' THEN p_person
          WHEN 'application' THEN p_application WHEN 'agent' THEN p_agent
        END
      )))
  )
  SELECT found.id, nullif(max(found.until), 'infinity')
  FROM found
  WHERE found.is_on
    AND (NOT found.is_test OR EXISTS (SELECT FROM control.teams WHERE teams.id = p_team AND teams.is_eval))
  GROUP BY found.id;
END
$$;

-- Steps 2 and 3. What is left of it, because the caller's own team keeps some things for chosen callers, and because
-- some applications get only what was chosen for them by name.
CREATE FUNCTION control.usable_things(
  p_team uuid, p_role uuid DEFAULT NULL, p_person uuid DEFAULT NULL, p_application uuid DEFAULT NULL,
  p_agent uuid DEFAULT NULL
) RETURNS TABLE (thing_id uuid, ends_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  v_is_limited boolean := EXISTS (SELECT FROM control.applications WHERE id = p_application AND is_limited);
BEGIN
  RETURN QUERY
  WITH chosen AS ( -- by the caller's own team, and by name: not "everybody in the team"
    SELECT grants.thing_id, grants.to_kind, coalesce(grants.ends_at, 'infinity') AS until
    FROM control.grants
    WHERE grants.given_in_team_id = p_team AND grants.to_team_id = p_team AND grants.may = 'use'
      AND (grants.ends_at IS NULL OR grants.ends_at > now())
      AND grants.to_id = CASE grants.to_kind
        WHEN 'role' THEN p_role WHEN 'person' THEN p_person
        WHEN 'application' THEN p_application WHEN 'agent' THEN p_agent
      END
  ), kept AS (
    SELECT kept_things.thing_id FROM control.kept_things WHERE kept_things.team_id = p_team
  ), checked AS (
    SELECT opened.thing_id, coalesce(opened.ends_at, 'infinity') AS opened_until,
      -- What the team decided for the thing itself counts, and otherwise what it decided for the box.
      CASE WHEN coalesce(itself.thing_id, whole.thing_id) IS NULL THEN 'infinity' ELSE (
        SELECT max(chosen.until) FROM chosen WHERE chosen.thing_id = coalesce(itself.thing_id, whole.thing_id)
      ) END AS kept_until,
      CASE WHEN NOT v_is_limited THEN 'infinity' ELSE (
        SELECT max(chosen.until) FROM chosen
        WHERE chosen.to_kind = 'application' AND chosen.thing_id IN (things.id, things.box_id)
      ) END AS limited_until
    FROM control.opened_things(p_team, p_role, p_person, p_application, p_agent) AS opened
    JOIN control.things ON things.id = opened.thing_id
    LEFT JOIN kept AS itself ON itself.thing_id = things.id
    LEFT JOIN kept AS whole ON whole.thing_id = things.box_id
  )
  SELECT checked.thing_id, nullif(least(opened_until, kept_until, limited_until), 'infinity')
  FROM checked
  WHERE kept_until IS NOT NULL AND limited_until IS NOT NULL; -- empty: the caller was not chosen
END
$$;

-- Does such a role, person or application exist in that team? Whoever shares a thing with another team cannot look
-- there, so this function does.
CREATE FUNCTION control.is_in_team(p_kind text, p_team uuid, p_id uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT CASE p_kind
    WHEN 'everyone' THEN true
    WHEN 'team' THEN EXISTS (SELECT FROM control.teams WHERE id = p_team AND status = 'active')
    WHEN 'role' THEN EXISTS (
      SELECT FROM control.roles WHERE id = p_id
        AND (team_id = p_team OR (team_id IS NULL AND p_team <> control.platform_team()))
    )
    WHEN 'person' THEN EXISTS (SELECT FROM control.team_members WHERE team_id = p_team AND user_id = p_id)
    WHEN 'application' THEN EXISTS (SELECT FROM control.applications WHERE team_id = p_team AND id = p_id)
    ELSE false
  END
$$;

-- The names in an access list. A team sees only grants that it gave or got, so it learns no other names.
CREATE FUNCTION control.name_of(p_kind text, p_id uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT CASE p_kind
    WHEN 'team' THEN (SELECT name FROM control.teams WHERE id = p_id)
    WHEN 'role' THEN (SELECT name FROM control.roles WHERE id = p_id)
    WHEN 'person' THEN (SELECT display_name FROM control.users WHERE id = p_id)
    WHEN 'application' THEN (SELECT name FROM control.applications WHERE id = p_id)
  END
$$;

-- One cannot give a thing to a team without naming it. So whoever shares something sees the names of all teams.
CREATE FUNCTION control.names_of_teams() RETURNS TABLE (id uuid, slug text, name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT id, slug, name FROM control.teams WHERE status = 'active' AND NOT is_eval ORDER BY name
$$;
