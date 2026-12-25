"use server";

import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { NewApplicationKey } from "@/control-plane/schema";
import { optional, readWhole, text } from "@/words/form-values";
import { readRupees } from "@/words/numbers";

const NOT_A_NUMBER = "Please write a whole number, or leave the field empty.";

export async function createKey(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const rpm_limit = optional(text(form, "rpm_limit"), readWhole);
  if (rpm_limit === "wrong") return refused(NOT_A_NUMBER, "rpm_limit");
  const days = optional(text(form, "days"), readWhole);
  if (days === "wrong") return refused(NOT_A_NUMBER, "days");
  const body = {
    name: text(form, "name"),
    application: text(form, "application"),
    environment: text(form, "environment") as NewApplicationKey["environment"],
    role_id: text(form, "role_id"),
    uses: form.getAll("uses") as NewApplicationKey["uses"],
    rpm_limit,
    days,
  };
  const api = await controlPlane();
  return change(api.POST("/api/teams/{team_id}/keys", { params: { path: { team_id } }, body }), (made) => made.secret);
}

export async function createOwnKey(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { name: text(form, "name"), days: Number(text(form, "days")) };
  const api = await controlPlane();
  const params = { path: { team_id } };
  return change(api.POST("/api/teams/{team_id}/own-keys", { params, body }), (made) => made.secret);
}

export async function changeKey(team_id: string, key_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const rpm_limit = optional(text(form, "rpm_limit"), readWhole);
  if (rpm_limit === "wrong") return refused(NOT_A_NUMBER, "rpm_limit");
  const params = { path: { team_id, key_id } };
  const body = { name: text(form, "name"), rpm_limit };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/keys/{key_id}", { params, body }));
}

export async function revokeKey(team_id: string, key_id: string, isOwn: boolean): Promise<Outcome> {
  const params = { path: { team_id, key_id } };
  const api = await controlPlane();
  if (isOwn) return change(api.DELETE("/api/teams/{team_id}/own-keys/{key_id}", { params }));
  return change(api.DELETE("/api/teams/{team_id}/keys/{key_id}", { params }));
}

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
