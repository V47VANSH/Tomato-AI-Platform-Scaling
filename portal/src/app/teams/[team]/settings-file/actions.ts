"use server";

import { revalidatePath } from "next/cache";

import { readRefusal } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { SettingsFile, SettingsReport } from "@/control-plane/schema";
import { actionName, differences } from "@/words/audit";

export type Change = { what: string; name: string; details: string[] };
export type Report = { isApplied: boolean; changes: Change[]; troubles: string[]; others: string[] };
/** What the control plane says to this text. The text stays with it: only what was looked at can be applied. */
export type Looked = { text: string; removesOthers: boolean } & ({ report: Report } | { problem: string });

/** Check a file, or apply it. Both give the same report. */
export async function sendSettings(
  team_id: string,
  text: string,
  removesOthers: boolean,
  isApplied: boolean,
): Promise<Looked> {
  const looked = { text, removesOthers };
  let settings: SettingsFile;
  try {
    settings = JSON.parse(text) as SettingsFile;
  } catch (error) {
    return { ...looked, problem: `This is not JSON: ${error instanceof Error ? error.message : "unknown"}` };
  }
  const client = await controlPlane();
  const question = { params: { path: { team_id } }, body: { settings, removes_others: removesOthers } };
  try {
    const { data, error } = isApplied
      ? await client.POST("/api/teams/{team_id}/settings-file", question)
      : await client.POST("/api/teams/{team_id}/settings-file/check", question);
    if (!data) return { ...looked, problem: readRefusal(error).detail };
    if (data.is_applied) revalidatePath("/", "layout");
    return { ...looked, report: inWords(data) };
  } catch {
    return { ...looked, problem: "The platform does not answer. Please look what has changed, then try again." };
  }
}

function inWords({ is_applied, changes, troubles, not_in_file }: SettingsReport): Report {
  return {
    isApplied: is_applied,
    changes: changes.map(({ action, name, before, after }) => ({
      what: actionName(action),
      name,
      details: differences({ before, after })
        .filter((one) => before && one.name !== "name") // of something new, its name is enough
        .map((one) => `${one.name}: ${one.before ?? "none"} → ${one.after ?? "none"}`),
    })),
    troubles: troubles.map(({ part, name, problem }) => `${[part, name].filter(Boolean).join(", ")}: ${problem}`),
    others: not_in_file,
  };
}
