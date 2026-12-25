/** Refunds for customers, in words for the people of a team. */

import type { Tone } from "@/components/badge";
import type { Refund, RefundRules } from "@/control-plane/schema";
import { readWhole, text } from "@/words/form-values";
import { exactRupees, readRupees } from "@/words/numbers";

export const REFUND_STATES: Record<Refund["status"], { word: string; tone: Tone }> = {
  paid: { word: "refunded", tone: "good" },
  waiting: { word: "waiting", tone: "info" },
  refused: { word: "refused", tone: "bad" },
};

/** After the names of the items. */
export const PROBLEMS: Record<Refund["problem"], string> = {
  missing: "missing",
  wrong: "wrong",
  cold: "arrived cold",
  damaged: "arrived damaged",
};

const RUPEE = 1_000_000;

/** What the form suggests for a team that has no rules yet. */
export const USUAL_REFUND_RULES: RefundRules = {
  most_for_an_order_micro_inr: 500 * RUPEE,
  most_for_a_customer_micro_inr: 1000 * RUPEE,
  most_for_an_agent_micro_inr: 20_000 * RUPEE,
  ceiling_micro_inr: 5000 * RUPEE,
  days: 2,
};

export function describeRules(rules: RefundRules): string {
  const [order, customer, agent, ceiling] = [
    rules.most_for_an_order_micro_inr,
    rules.most_for_a_customer_micro_inr,
    rules.most_for_an_agent_micro_inr,
    rules.ceiling_micro_inr,
  ].map(exactRupees);
  const days = rules.days === 1 ? "one day" : `${rules.days} days`;
  return `Without a person, an agent refunds up to ${order} for an order, ${customer} to a customer and ${agent} in all within 24 hours. Nobody can approve more than ${ceiling}, or later than ${days} after the delivery.`;
}

/** Null if one of the values is not a number. */
export function readRefundRules(form: FormData): RefundRules | null {
  const [order, customer, agent, ceiling] = [
    "most_for_an_order",
    "most_for_a_customer",
    "most_for_an_agent",
    "ceiling",
  ].map((name) => readRupees(text(form, name)));
  const days = readWhole(text(form, "days"));
  const isWhole = [order, customer, agent, ceiling, days].every((value) => typeof value === "number");
  if (!isWhole) return null;
  return {
    most_for_an_order_micro_inr: order!,
    most_for_a_customer_micro_inr: customer!,
    most_for_an_agent_micro_inr: agent!,
    ceiling_micro_inr: ceiling!,
    days: days!,
  };
}
