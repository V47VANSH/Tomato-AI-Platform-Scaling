/** For the few things that no page can do. As the administrator of the database, inside its container. */

import { execFileSync } from "node:child_process";

export function run(sql: string): void {
  const psql = ["compose", "exec", "-T", "postgres", "psql", "-U", "tomato", "-d", "tomato", "-qv", "ON_ERROR_STOP=1"];
  execFileSync("docker", psql, { input: sql, stdio: ["pipe", "ignore", "inherit"], cwd: ".." });
}
