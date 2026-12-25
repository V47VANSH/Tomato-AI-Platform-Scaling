"use server";

import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { BudgetInUse } from "@/control-plane/schema";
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
