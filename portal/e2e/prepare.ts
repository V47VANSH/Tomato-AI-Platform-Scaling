/**
 * Before the first test: the platform has to know the admin of the tests. After the last one: what the tests made is
 * taken away again, because this can be the database that somebody works with.
 */

import { run } from "./database";
import { apiOf, FIRST_ADMIN, signIn, SUPPORT_TEAM, TEST_DOMAIN, TEST_SLUG } from "./platform";

export default async function prepare(): Promise<() => void> {
  const { session, id } = await signIn(FIRST_ADMIN.email, FIRST_ADMIN.password);
  const isKnown = async () => {
    const { data } = await apiOf(session).GET("/api/me");
    return !!data?.teams.some((team) => team.is_platform);
  };
  if (await isKnown()) return tidyUp;

  // Somebody else is the first admin of this database already. So the one of the tests is put beside them.
  run(`
    INSERT INTO control.users (id, email, display_name) VALUES ('${id}', '${FIRST_ADMIN.email}', 'Admin of the tests')
      ON CONFLICT (id) DO NOTHING; -- an earlier run was stopped before it could tidy up
    INSERT INTO control.team_members (team_id, user_id, role_id)
      SELECT team_id, '${id}', id FROM control.roles WHERE is_default AND name = 'Admin' AND team_id IS NOT NULL;
  `);
  if (!(await isKnown())) throw new Error("the admin of the tests has no rights");
  return () => {
    tidyUp();
    run(`
      DELETE FROM control.ended_sessions WHERE user_id = '${id}';
      DELETE FROM control.team_members WHERE user_id = '${id}';
      DELETE FROM control.users WHERE id = '${id}';
    `);
  };
}

/** The teams stay, without people and as teams of a test, because their audit logs can never be deleted. */
function tidyUp(): void {
  run(`
    DELETE FROM knowledge.bases WHERE name LIKE '${TEST_SLUG}%'; -- with all that is in them
    DELETE FROM demo.customers WHERE id IN ( -- with their orders and refunds
      SELECT customer_id FROM agents.sessions JOIN control.teams ON teams.id = sessions.team_id
      WHERE teams.slug = '${SUPPORT_TEAM}'
    );
    BEGIN;
    -- No console can take the last admin from a team. This switches such rules off, for this moment only.
    SET LOCAL session_replication_role = replica;
    CREATE TEMP TABLE person ON COMMIT DROP AS SELECT id FROM control.users WHERE email LIKE '%@${TEST_DOMAIN}';
    DELETE FROM control.ended_sessions WHERE user_id IN (SELECT id FROM person);
    DELETE FROM control.team_members WHERE user_id IN (SELECT id FROM person);
    DELETE FROM control.users WHERE id IN (SELECT id FROM person);
    UPDATE control.teams SET is_eval = true, status = 'disabled' WHERE slug LIKE '${TEST_SLUG}%';
    DELETE FROM control.change_requests WHERE team_id IN (SELECT id FROM control.teams WHERE slug LIKE '${TEST_SLUG}%');
    -- The accounts, models and routes of the tests begin like the names of their teams, also those of the Platform team.
    CREATE TEMP TABLE model ON COMMIT DROP AS SELECT id FROM control.models WHERE alias LIKE '${TEST_SLUG}%';
    CREATE TEMP TABLE route ON COMMIT DROP AS SELECT id FROM control.routes WHERE name LIKE '${TEST_SLUG}%';
    DELETE FROM control.route_targets WHERE model_id IN (SELECT id FROM model) OR route_id IN (SELECT id FROM route);
    DELETE FROM control.routes WHERE id IN (SELECT id FROM route);
    DELETE FROM control.model_prices WHERE model_id IN (SELECT id FROM model);
    DELETE FROM control.models WHERE id IN (SELECT id FROM model);
    DELETE FROM control.providers WHERE name LIKE '${TEST_SLUG}%';
    CREATE TEMP TABLE checks ON COMMIT DROP AS SELECT id FROM control.guardrail_groups WHERE name LIKE '${TEST_SLUG}%';
    DELETE FROM control.policies WHERE group_id IN (SELECT id FROM checks);
    DELETE FROM control.guardrail_groups WHERE id IN (SELECT id FROM checks);
    DELETE FROM control.limits WHERE name LIKE '${TEST_SLUG}%';
    -- Triggers are off here, so nothing is removed together with something else.
    CREATE TEMP TABLE server ON COMMIT DROP AS SELECT id FROM control.tool_servers WHERE name LIKE '${TEST_SLUG}%';
    DELETE FROM control.virtual_tools WHERE server_id IN (SELECT id FROM server);
    DELETE FROM control.tools WHERE server_id IN (SELECT id FROM server);
    DELETE FROM control.tool_servers WHERE id IN (SELECT id FROM server);
    DELETE FROM control.change_requests WHERE proposal->>'name' LIKE '${TEST_SLUG}%';
    COMMIT;
  `);
}
