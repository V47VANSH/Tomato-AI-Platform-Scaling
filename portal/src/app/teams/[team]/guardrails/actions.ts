"use server";

import { change, look, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { Guardrails, PolicyForm } from "@/control-plane/schema";
import { type CheckTexts, readCheck } from "@/words/checks";
import { readConditions } from "@/words/conditions";
import { text } from "@/words/form-values";

const SUBJECTS = ["application", "environment", "person", "model", "route"] as const;
const IS_ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

export async function setGuardrails(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const lines = text(form, "blocked_topics").split("\n");
  const body: Guardrails = {
    pii_mode: text(form, "pii_mode") as Guardrails["pii_mode"],
    blocked_topics: lines.map((line) => line.trim()).filter(Boolean),
    schema_repair: form.has("schema_repair"),
  };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/guardrails", { params: { path: { team_id } }, body }));
}

/** Without a group: a new one. */
export async function saveGroup(team_id: string, group_id: string | null, _: Outcome, form: FormData) {
  const checks = [];
  for (const texts of form.getAll("check")) {
    const check = readCheck(JSON.parse(String(texts)) as CheckTexts);
    if ("problem" in check) return refused(check.problem);
    checks.push(check);
  }
  const body = { name: text(form, "name"), description: text(form, "description"), checks };
  const api = await controlPlane();
  const address = "/api/teams/{team_id}/guardrail-groups";
  if (!group_id) return change(api.POST(address, { params: { path: { team_id } }, body }));
  return change(api.PUT(`${address}/{group_id}`, { params: { path: { team_id, group_id } }, body }));
}

export async function removeGroup(team_id: string, group_id: string): Promise<Outcome> {
  const params = { path: { team_id, group_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/guardrail-groups/{group_id}", { params }));
}

export async function savePolicy(team_id: string, policy_id: string | null, _: Outcome, form: FormData) {
  const api = await controlPlane();
  const members = await look(api.GET("/api/teams/{team_id}/members", { params: { path: { team_id } } }));
  const ids = Object.fromEntries(members.map((member) => [member.email.toLowerCase(), member.id]));

  const conditions = [];
  for (const field of ["only_for", "exceptions"]) {
    const found = readConditions(text(form, field), SUBJECTS);
    if ("problem" in found) return refused(found.problem);
    for (const condition of found.read.filter(({ about }) => about === "person")) {
      const stranger = condition.values.find((email) => !ids[email.toLowerCase()] && !IS_ID.test(email));
      if (stranger) return refused(`Nobody in this team has the email ${stranger}.`);
      condition.values = condition.values.map((email) => ids[email.toLowerCase()] ?? email);
    }
    conditions.push(found.read);
  }
  const body: PolicyForm = {
    name: text(form, "name"),
    group_id: text(form, "group_id"),
    covers: (text(form, "covers") || "own") as PolicyForm["covers"],
    chosen_teams: form.getAll("chosen_team").map(String),
    places: form.getAll("place") as PolicyForm["places"],
    is_on: form.has("is_on"),
    only_watches: form.has("only_watches"),
    only_for: conditions[0]!,
    exceptions: conditions[1]!,
    message: text(form, "message"),
  };
  if (body.places.length === 0) return refused("Choose at least one place where the policy looks.");
  const address = "/api/teams/{team_id}/policies";
  if (!policy_id) return change(api.POST(address, { params: { path: { team_id } }, body }));
  return change(api.PUT(`${address}/{policy_id}`, { params: { path: { team_id, policy_id } }, body }));
}

export async function removePolicy(team_id: string, policy_id: string): Promise<Outcome> {
  const params = { path: { team_id, policy_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/policies/{policy_id}", { params }));
}
