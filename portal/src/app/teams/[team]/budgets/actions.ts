"use server";

import { readAimOfLimit } from "@/app/teams/[team]/guardrails/read-aim";
import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { BudgetInUse, ChannelForm, LimitForm } from "@/control-plane/schema";
import { optional, readWhole, text } from "@/words/form-values";
import { readRupees } from "@/words/numbers";

type Period = BudgetInUse["period"];
const NOT_AN_AMOUNT = "Please write an amount in rupees, like 1,50,000 or 99.50.";

export async function setBudget(team_id: string, period: Period, _: Outcome, form: FormData): Promise<Outcome> {
  const limit_micro_inr = optional(text(form, "rupees"), readRupees);
  if (limit_micro_inr === "wrong") return refused(NOT_AN_AMOUNT, "rupees");
  const limit_tokens = optional(text(form, "tokens"), readWhole);
  if (limit_tokens === "wrong") return refused("Please write a whole number of tokens.", "tokens");
  const params = { path: { team_id, period } };
  const body = { limit_micro_inr, limit_tokens };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/budgets/{period}", { params, body }));
}

export async function removeBudget(team_id: string, period: Period): Promise<Outcome> {
  const params = { path: { team_id, period } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/budgets/{period}", { params }));
}

export async function askForBiggerCap(team_id: string, period: Period, _: Outcome, form: FormData): Promise<Outcome> {
  const cap_micro_inr = readRupees(text(form, "cap"));
  if (cap_micro_inr === null) return refused(NOT_AN_AMOUNT, "cap");
  const body = { period, cap_micro_inr, note: text(form, "note") };
  const params = { path: { team_id } };
  return change((await controlPlane()).POST("/api/teams/{team_id}/change-requests/bigger-caps", { params, body }));
}

export async function setCap(team_id: string, period: Period, _: Outcome, form: FormData): Promise<Outcome> {
  const cap_micro_inr = readRupees(text(form, "cap"));
  if (cap_micro_inr === null) return refused(NOT_AN_AMOUNT, "cap");
  const params = { path: { team_id, period } };
  const body = { cap_micro_inr };
  return change((await controlPlane()).PUT("/api/platform/teams/{team_id}/caps/{period}", { params, body }));
}

/** Without a limit: a new one. */
export async function saveLimit(team_id: string, limit_id: string | null, _: Outcome, form: FormData) {
  const limit_micro_inr = optional(text(form, "rupees"), readRupees);
  if (limit_micro_inr === "wrong") return refused(NOT_AN_AMOUNT, "rupees");
  const [limit_tokens, limit_requests] = [
    optional(text(form, "tokens"), readWhole),
    optional(text(form, "requests"), readWhole),
  ];
  if (limit_tokens === "wrong") return refused("Please write a whole number of tokens.", "tokens");
  if (limit_requests === "wrong") return refused("Please write a whole number of requests.", "requests");
  if (limit_micro_inr === null && limit_tokens === null && limit_requests === null) {
    return refused("Write an amount in rupees, in tokens or in requests.", "rupees");
  }
  const aim = await readAimOfLimit(team_id, form);
  if ("problem" in aim) return refused(aim.problem);
  const body: LimitForm = {
    name: text(form, "name"),
    for_each: text(form, "for_each") as LimitForm["for_each"],
    period: text(form, "period") as LimitForm["period"],
    limit_micro_inr,
    limit_tokens,
    limit_requests,
    only_warns: form.has("only_warns"),
    ...aim,
  };
  const api = await controlPlane();
  const address = "/api/teams/{team_id}/limits";
  if (!limit_id) return change(api.POST(address, { params: { path: { team_id } }, body }));
  return change(api.PUT(`${address}/{limit_id}`, { params: { path: { team_id, limit_id } }, body }));
}

export async function removeLimit(team_id: string, limit_id: string): Promise<Outcome> {
  const params = { path: { team_id, limit_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/limits/{limit_id}", { params }));
}

export async function addChannel(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body: ChannelForm = {
    name: text(form, "name"),
    kind: text(form, "kind") as ChannelForm["kind"],
    address: text(form, "address"),
  };
  const params = { path: { team_id } };
  return change((await controlPlane()).POST("/api/teams/{team_id}/alert-channels", { params, body }));
}

export async function testChannel(team_id: string, channel_id: string): Promise<Outcome> {
  const params = { path: { team_id, channel_id } };
  return change((await controlPlane()).POST("/api/teams/{team_id}/alert-channels/{channel_id}/test", { params }));
}

export async function removeChannel(team_id: string, channel_id: string): Promise<Outcome> {
  const params = { path: { team_id, channel_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/alert-channels/{channel_id}", { params }));
}
