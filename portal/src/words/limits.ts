/** Limits and alerts in words. */

import type { Alert, Limit } from "@/control-plane/schema";
import { count, rupees } from "@/words/numbers";

export const FOR_EACH: Record<Limit["for_each"], { name: string; choice: string }> = {
  person: { name: "each person", choice: "Each person" },
  application: { name: "each application", choice: "Each application" },
  team: { name: "each team", choice: "Each team" },
  model: { name: "each model", choice: "Each model" },
  provider: { name: "each provider account", choice: "Each provider account" },
  together: { name: "together", choice: "Everything together, in one sum" },
};

export const PERIODS: Record<Limit["period"], string> = {
  minute: "a minute",
  hour: "an hour",
  day: "a day",
  week: "a week",
  month: "a month",
  quarter: "a quarter",
  total: "in total",
};

type Amounts = Pick<Limit, "limit_micro_inr" | "limit_tokens" | "limit_requests">;
type Used = { micro_inr: number; tokens: number; requests: number };

/** "₹200 or 500 requests a day" */
export function describeAmounts(limit: Amounts & Pick<Limit, "period">): string {
  const amounts = [
    limit.limit_micro_inr !== null && rupees(limit.limit_micro_inr),
    limit.limit_tokens !== null && `${count(limit.limit_tokens)} tokens`,
    limit.limit_requests !== null && `${count(limit.limit_requests)} requests`,
  ];
  return `${amounts.filter(Boolean).join(" or ")} ${PERIODS[limit.period]}`;
}

/** Those that count for this provider account, because they name it or are for each. */
export function limitsOfAccount(limits: Limit[], account: string): Limit[] {
  const names = (conditions: Limit["only_for"]) =>
    conditions.filter(({ about }) => about === "provider").flatMap(({ values }) => values);
  return limits.filter(({ for_each, only_for, exceptions }) => {
    const chosen = names(only_for);
    if (chosen.length === 0 && for_each !== "provider") return false;
    return (chosen.length === 0 || chosen.includes(account)) && !names(exceptions).includes(account);
  });
}

/** Of the amounts that are limited, the one that is used up first: that is what somebody has to know. */
export function nearest(limit: Amounts, used: Used): { used: number; limit: number; words: string } {
  const measures = [
    { used: used.micro_inr, limit: limit.limit_micro_inr, write: rupees, unit: "" },
    { used: used.tokens, limit: limit.limit_tokens, write: count, unit: " tokens" },
    { used: used.requests, limit: limit.limit_requests, write: count, unit: " requests" },
  ].flatMap(({ limit, ...rest }) => (limit === null ? [] : [{ ...rest, limit }]));
  const shareOf = (one: { used: number; limit: number }) => (one.limit > 0 ? one.used / one.limit : 1);
  const first = measures.sort((one, other) => shareOf(other) - shareOf(one))[0]!; // a limit has at least one amount
  return {
    used: first.used,
    limit: first.limit,
    words: `${first.write(first.used)} of ${first.write(first.limit)}${first.unit}`,
  };
}

/** "Asha: limit “Each person”" or "The budget of Refunds" */
export function describeAlert({ name, subject, team }: Alert): string {
  if (!name) return `The budget of ${team}`;
  return `${subject || "Everybody together"}: limit “${name}”`;
}

export function describeUse({ what, used, allowed }: Alert): string {
  const write = (number: number) => (what === "money" ? rupees(number) : count(number));
  return `${write(used)} of ${write(allowed)}${what === "money" ? "" : ` ${what}`}`;
}
