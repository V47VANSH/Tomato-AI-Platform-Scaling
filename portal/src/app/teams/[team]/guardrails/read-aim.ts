import "server-only";

import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { Limit, Policy } from "@/control-plane/schema";
import { readConditions } from "@/words/conditions";
import { text } from "@/words/form-values";

const SUBJECTS = ["application", "environment", "person", "model", "route"] as const;
const SUBJECTS_OF_LIMITS = [...SUBJECTS, "provider"] as const; // a policy looks before anybody knows who will be asked

type AimOf<Rule extends Policy | Limit> = Pick<Rule, "covers" | "chosen_teams" | "only_for" | "exceptions">;
type Problem = { problem: string };
const IS_ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

/** What somebody typed into AimFields for a policy. */
export function readAim(team_id: string, form: FormData): Promise<AimOf<Policy> | Problem> {
  return read(team_id, form, SUBJECTS);
}

/** The same for a limit, which can also ask for the provider account. */
export function readAimOfLimit(team_id: string, form: FormData): Promise<AimOf<Limit> | Problem> {
  return read(team_id, form, SUBJECTS_OF_LIMITS);
}

/** The database knows people by their id. */
async function read<Subject extends string>(team_id: string, form: FormData, subjects: readonly Subject[]) {
  const api = await controlPlane();
  const members = await look(api.GET("/api/teams/{team_id}/members", { params: { path: { team_id } } }));
  // Not everybody sees emails. A name that two people have means nobody.
  const names = members.map((member) => (member.email ?? member.name).toLowerCase());
  const ids = Object.fromEntries(
    members.flatMap(({ id }, place) =>
      names.filter((name) => name === names[place]).length > 1 ? [] : [[names[place], id]],
    ),
  );

  const conditions = [];
  for (const field of ["only_for", "exceptions"]) {
    const found = readConditions(text(form, field), subjects);
    if ("problem" in found) return found;
    for (const condition of found.read.filter(({ about }) => about === "person")) {
      const stranger = condition.values.find((name) => !ids[name.toLowerCase()] && !IS_ID.test(name));
      if (stranger) return { problem: `This team has nobody, or more than one person, called ${stranger}.` };
      condition.values = condition.values.map((name) => ids[name.toLowerCase()] ?? name);
    }
    conditions.push(found.read);
  }
  return {
    covers: (text(form, "covers") || "own") as Policy["covers"],
    chosen_teams: form.getAll("chosen_team").map(String),
    only_for: conditions[0]!,
    exceptions: conditions[1]!,
  };
}
