-- A team of tests knew everything that is made of test models, so also the names of the routes that other teams of tests had
-- made. It could not use them. The teams of the evaluators are teams of tests, and one must not see what another one builds.
-- Now it knows the test things of the Platform team, and what somebody has given to it.
GRANT CREATE ON SCHEMA control TO function_owner;
SET LOCAL ROLE function_owner;

CREATE OR REPLACE FUNCTION control.known_things(p_team uuid) RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  WITH known AS (
    SELECT id, box_id FROM control.things WHERE team_id = p_team
    UNION
    SELECT things.id, things.box_id
    FROM control.grants
    JOIN control.things ON (things.id = grants.thing_id OR things.box_id = grants.thing_id)
      AND things.team_id = grants.given_in_team_id
    WHERE p_team IS NOT NULL AND things.is_approved
      AND (NOT things.is_test OR EXISTS (SELECT FROM control.teams WHERE id = p_team AND is_eval))
      AND (grants.to_kind = 'everyone' OR grants.to_team_id = p_team)
    UNION
    SELECT id, box_id FROM control.things WHERE p_team IS NOT NULL AND is_listed AND is_approved AND NOT is_test
    UNION
    SELECT id, box_id FROM control.things
    WHERE is_test AND team_id = control.platform_team()
      AND EXISTS (SELECT FROM control.teams WHERE id = p_team AND is_eval)
  )
  SELECT id FROM known UNION SELECT box_id FROM known WHERE box_id IS NOT NULL
$$;

RESET ROLE;
REVOKE CREATE ON SCHEMA control FROM function_owner;
