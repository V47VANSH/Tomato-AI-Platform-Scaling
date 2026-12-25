/** Everything that the platform has written: the logs of all its services, and every file on their disks. */

import { execFileSync } from "node:child_process";

function compose(...command: string[]): string {
  return execFileSync("docker", ["compose", ...command], { cwd: "..", encoding: "utf8", maxBuffer: 2 ** 30 });
}

export function readLogs(): string {
  return compose("logs", "--no-color", "--since", "10m");
}

/** Which of these texts are in any file. We ask no database: they also keep a journal of all that was ever written. */
export function findOnDisks(texts: string[]): string[] {
  type Service = { volumes?: { type: string; target: string }[] };
  const services: Record<string, Service> = JSON.parse(compose("config", "--format", "json")).services;
  const found = Object.entries(services).flatMap(([name, { volumes = [] }]) => {
    const folders = volumes.filter((one) => one.type === "volume").map((one) => one.target);
    if (!folders.length) return [];
    // The texts go in as arguments of the script, so nothing in them can be a command.
    const search = `for text in "$@"; do grep -rqsF -e "$text" ${folders.join(" ")} && echo "$text"; done; true`;
    return compose("exec", "-T", name, "sh", "-c", search, "search", ...texts).split("\n");
  });
  return texts.filter((text) => found.includes(text));
}
