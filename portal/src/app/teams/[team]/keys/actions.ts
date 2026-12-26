"use server";

import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { KeyRules, NewApplicationKey } from "@/control-plane/schema";
import type { DataLevel } from "@/words/providers";
import { optional, readWhole, text } from "@/words/form-values";

const NOT_A_NUMBER = "Please write a whole number, or leave the field empty.";

export async function createApplication(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = {
    name: text(form, "name"),
    description: text(form, "description"),
    owner_id: text(form, "owner_id") || null,
  };
  return change(
    (await controlPlane()).POST("/api/teams/{team_id}/applications", { params: { path: { team_id } }, body }),
  );
}

export async function changeApplication(
  team_id: string,
  application_id: string,
  _: Outcome,
  form: FormData,
): Promise<Outcome> {
  const params = { path: { team_id, application_id } };
  const body = {
    description: text(form, "description"),
    owner_id: text(form, "owner_id") || null,
    is_limited: form.has("is_limited"),
    is_disabled: form.has("is_disabled"),
    data_level: (text(form, "data_level") || null) as DataLevel | null,
  };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/applications/{application_id}", { params, body }));
}

export async function createKey(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const rpm_limit = optional(text(form, "rpm_limit"), readWhole);
  if (rpm_limit === "wrong") return refused(NOT_A_NUMBER, "rpm_limit");
  const days = optional(text(form, "days"), readWhole);
  if (days === "wrong") return refused(NOT_A_NUMBER, "days");
  const body = {
    name: text(form, "name"),
    application_id: text(form, "application_id"),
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

/** For somebody's own assistant. It reads numbers and nothing else. */
export async function createReportKey(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { name: text(form, "name"), days: Number(text(form, "days")) };
  const api = await controlPlane();
  const params = { path: { team_id } };
  return change(api.POST("/api/teams/{team_id}/report-keys", { params, body }), (made) => made.secret);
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

export async function renewKey(team_id: string, key_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const params = { path: { team_id, key_id } };
  const body = { hours: Number(text(form, "hours")) };
  const api = await controlPlane();
  return change(api.POST("/api/teams/{team_id}/keys/{key_id}/renewals", { params, body }), (made) => made.secret);
}

/** One network in each line. */
export async function setNetworks(
  team_id: string,
  application_id: string,
  _: Outcome,
  form: FormData,
): Promise<Outcome> {
  const params = { path: { team_id, application_id } };
  const body = {
    networks: text(form, "networks")
      .split(/[\s,]+/)
      .filter(Boolean),
  };
  const address = "/api/teams/{team_id}/applications/{application_id}/networks";
  return change((await controlPlane()).PUT(address, { params, body }));
}

export async function changeKeyRules(_: Outcome, form: FormData): Promise<Outcome> {
  const application_days = optional(text(form, "application_days"), readWhole);
  if (application_days === "wrong") return refused(NOT_A_NUMBER, "application_days");
  const body: KeyRules = {
    application_days,
    own_days: Number(text(form, "own_days")),
    needs_owner: form.has("needs_owner"),
  };
  return change((await controlPlane()).PUT("/api/platform/key-rules", { body }));
}
