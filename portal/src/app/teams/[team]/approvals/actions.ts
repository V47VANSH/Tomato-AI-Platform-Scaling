"use server";

import { readAim } from "@/app/teams/[team]/guardrails/read-aim";
import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { ToolRuleForm } from "@/control-plane/schema";
import { partsOf, text } from "@/words/form-values";
import { readDemands } from "@/words/tool-rules";

export async function decideAboutCall(
  team_id: string,
  call_id: string,
  is_approved: boolean,
  _: Outcome,
  form: FormData,
): Promise<Outcome> {
  const body = { is_approved, reason: text(form, "reason") };
  const params = { path: { team_id, call_id } };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/tool-calls/{call_id}", { params, body }));
}

export async function decideAboutRefund(
  team_id: string,
  refund_id: string,
  is_approved: boolean,
  _: Outcome,
  form: FormData,
): Promise<Outcome> {
  const body = { is_approved, note: text(form, "note") };
  const params = { path: { team_id, refund_id } };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/refunds/{refund_id}", { params, body }));
}

/** Without an id: a new one. */
export async function saveRule(team_id: string, rule_id: string | null, _: Outcome, form: FormData): Promise<Outcome> {
  const demands = readDemands(text(form, "arguments"));
  if (!demands) return refused("Write each one like amount > 500, in a line of its own.", "arguments");
  const aim = await readAim(team_id, form);
  if ("problem" in aim) return refused(aim.problem);
  const body: ToolRuleForm = {
    name: text(form, "name"),
    outcome: text(form, "outcome") as ToolRuleForm["outcome"],
    tools: partsOf(text(form, "tools"), "\n"),
    effects: form.getAll("effect") as ToolRuleForm["effects"],
    arguments: demands,
    ...aim,
  };
  const api = await controlPlane();
  const address = "/api/teams/{team_id}/tool-rules";
  if (!rule_id) return change(api.POST(address, { params: { path: { team_id } }, body }));
  return change(api.PUT(`${address}/{rule_id}`, { params: { path: { team_id, rule_id } }, body }));
}

export async function removeRule(team_id: string, rule_id: string): Promise<Outcome> {
  const params = { path: { team_id, rule_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/tool-rules/{rule_id}", { params }));
}
