import "server-only";

import type { Aim } from "@/app/teams/[team]/guardrails/aim-fields";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readConditions } from "@/words/conditions";
import { text } from "@/words/form-values";

const SUBJECTS = ["application", "environment", "person", "model", "route"] as const;
const IS_ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

/** What somebody typed into AimFields. The database knows people by their id. */
export async function readAim(team_id: string, form: FormData): Promise<Aim | { problem: string }> {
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
    const found = readConditions(text(form, field), SUBJECTS);
    if ("problem" in found) return found;
    for (const condition of found.read.filter(({ about }) => about === "person")) {
      const stranger = condition.values.find((name) => !ids[name.toLowerCase()] && !IS_ID.test(name));
      if (stranger) return { problem: `This team has nobody, or more than one person, called ${stranger}.` };
      condition.values = condition.values.map((name) => ids[name.toLowerCase()] ?? name);
    }
    conditions.push(found.read);
  }
  return {
    covers: (text(form, "covers") || "own") as Aim["covers"],
    chosen_teams: form.getAll("chosen_team").map(String),
    only_for: conditions[0]!,
    exceptions: conditions[1]!,
  };
}
