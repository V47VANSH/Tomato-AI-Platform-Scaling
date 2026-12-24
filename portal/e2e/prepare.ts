/**
 * Before the first test: the platform has to know the admin of the tests. After the last one: what the tests made is
 * taken away again, because this can be the database that somebody works with.
 */

import { execFileSync } from "node:child_process";

import { apiOf, FIRST_ADMIN, signIn, TEST_DOMAIN, TEST_SLUG } from "./platform";

export default async function prepare(): Promise<() => void> {
  const { session, id } = await signIn(FIRST_ADMIN.email, FIRST_ADMIN.password);
  const isKnown = async () => {
    const { data } = await apiOf(session).GET("/api/me");
    return !!data?.teams.some((team) => team.is_platform);
  };
  if (await isKnown()) return tidyUp;

  // Somebody else is the first admin of this database already. So the one of the tests is put beside them.
  run(`
    INSERT INTO control.users (id, email, display_name) VALUES ('${id}', '${FIRST_ADMIN.email}', 'Admin of the tests');
    INSERT INTO control.team_members (team_id, user_id, role_id)
      SELECT team_id, '${id}', id FROM control.roles WHERE is_default AND name = 'Admin' AND team_id IS NOT NULL;
  `);
  if (!(await isKnown())) throw new Error("the admin of the tests has no rights");
  return () => {
    tidyUp();
    run(`DELETE FROM control.team_members WHERE user_id = '${id}'; DELETE FROM control.users WHERE id = '${id}';`);
  };
}

/** The teams stay, without people and as teams of a test, because their audit logs can never be deleted. */
function tidyUp(): void {
  run(`
    BEGIN;
    -- No console can take the last admin from a team. This switches such rules off, for this moment only.
    SET LOCAL session_replication_role = replica;
    CREATE TEMP TABLE person ON COMMIT DROP AS SELECT id FROM control.users WHERE email LIKE '%@${TEST_DOMAIN}';
    DELETE FROM control.team_members WHERE user_id IN (SELECT id FROM person);
    DELETE FROM control.users WHERE id IN (SELECT id FROM person);
    UPDATE control.teams SET is_eval = true, status = 'disabled' WHERE slug LIKE '${TEST_SLUG}%';
    COMMIT;
  `);
}

function run(sql: string): void {
  const psql = ["compose", "exec", "-T", "postgres", "psql", "-U", "tomato", "-d", "tomato", "-qv", "ON_ERROR_STOP=1"];
  execFileSync("docker", psql, { input: sql, stdio: ["pipe", "ignore", "inherit"], cwd: ".." });
}
