"use server";

import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { text } from "@/words/form-values";
import { readRupees } from "@/words/numbers";

export async function createTeam(_: Outcome, form: FormData): Promise<Outcome> {
  const body = { name: text(form, "name"), slug: text(form, "slug") };
  return change((await controlPlane()).POST("/api/platform/teams", { body }));
}

export async function changeTeam(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { name: text(form, "name"), is_disabled: form.has("is_disabled") };
  return change((await controlPlane()).PUT("/api/platform/teams/{team_id}", { params: { path: { team_id } }, body }));
}

export async function giveAdmin(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const params = { path: { team_id, person_id: text(form, "person_id") } };
  return change((await controlPlane()).PUT("/api/platform/teams/{team_id}/admins/{person_id}", { params }));
}

export async function setMonthCap(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const cap_micro_inr = readRupees(text(form, "cap"));
  if (cap_micro_inr === null) return refused("Please write an amount, like 50,000.", "cap");
  const params = { path: { team_id, period: "month" as const } };
  const body = { cap_micro_inr };
  return change((await controlPlane()).PUT("/api/platform/teams/{team_id}/caps/{period}", { params, body }));
}
