"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { NewGrant } from "@/control-plane/schema";
import { text } from "@/words/form-values";

const A_DAY = 86_400_000; // in milliseconds

/** For the one who asks, or for an application of the team. */
export async function askForAccess(team_id: string, thing_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = {
    thing_id,
    application_id: text(form, "application_id") || null,
    days: Number(text(form, "days")) || null, // empty: for good
    note: text(form, "note"),
  };
  const params = { path: { team_id } };
  return change((await controlPlane()).POST("/api/teams/{team_id}/change-requests/access", { params, body }));
}

/** "to" is what somebody chose in the list: "everyone", or for example "role 0199…" */
export async function giveAccess(team_id: string, thing_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const [to_kind, id] = text(form, "to").split(" ") as [NewGrant["to_kind"], string | undefined];
  const days = Number(text(form, "days"));
  const body: NewGrant = {
    may: (text(form, "may") || "use") as NewGrant["may"],
    to_kind,
    to_team_id: to_kind === "team" ? id : null,
    to_id: to_kind === "team" ? null : (id ?? null),
    ends_at: days ? new Date(Date.now() + days * A_DAY).toISOString() : null,
  };
  const params = { path: { team_id, thing_id } };
  return change((await controlPlane()).POST("/api/teams/{team_id}/things/{thing_id}/access", { params, body }));
}

export async function takeAccessBack(team_id: string, thing_id: string, grant_id: string): Promise<Outcome> {
  const params = { path: { team_id, thing_id, grant_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/things/{thing_id}/access/{grant_id}", { params }));
}

export async function switchAccess(team_id: string, thing_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const params = { path: { team_id, thing_id } };
  const body = { is_kept: form.has("is_kept"), is_listed: form.has("is_listed") };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/things/{thing_id}/access", { params, body }));
}
