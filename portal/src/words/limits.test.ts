import { expect, test } from "vitest";

import type { Alert, Limit } from "@/control-plane/schema";
import { describeAlert, describeAmounts, describeUse, limitsOfAccount, nearest } from "@/words/limits";

const RUPEE = 1_000_000;

test("a limit is one short sentence", () => {
  const nothing = { limit_micro_inr: null, limit_tokens: null, limit_requests: null };
  expect(describeAmounts({ ...nothing, limit_requests: 500, period: "minute" })).toBe("500 requests a minute");
  expect(
    describeAmounts({ limit_micro_inr: 200 * RUPEE, limit_tokens: 1_000_000, limit_requests: null, period: "day" }),
  ).toBe("₹200.00 or 1M tokens a day");
});

test("the amount that is used up first is shown", () => {
  const limit = { limit_micro_inr: 200 * RUPEE, limit_tokens: null, limit_requests: 10 };
  expect(nearest(limit, { micro_inr: 50 * RUPEE, tokens: 9_999, requests: 8 }).words).toBe("8 of 10 requests");
  expect(nearest(limit, { micro_inr: 190 * RUPEE, tokens: 0, requests: 8 }).words).toBe("₹190.00 of ₹200.00");
  expect(nearest({ ...limit, limit_requests: 0 }, { micro_inr: 1, tokens: 0, requests: 0 }).limit).toBe(0);
});

test("the limits of one provider account are those that name it, or are for each", () => {
  const about = (...values: string[]) => [{ about: "provider" as const, label: "", values }];
  const limit = (name: string, changes: Partial<Limit>) =>
    ({ name, for_each: "together", only_for: [], exceptions: [], ...changes }) as unknown as Limit;
  const limits = [
    limit("groq", { only_for: about("groq") }),
    limit("two", { only_for: about("gemini", "groq") }),
    limit("each", { for_each: "provider" }),
    limit("each but groq", { for_each: "provider", exceptions: about("groq") }),
    limit("gemini", { only_for: about("gemini") }),
    limit("everything", {}),
  ];
  expect(limitsOfAccount(limits, "groq").map(({ name }) => name)).toEqual(["groq", "two", "each"]);
});

test("an alert says whose limit it is, and how much is used", () => {
  const alert = (changes: Partial<Alert>) =>
    ({
      name: "Each person",
      subject: "Asha",
      team: "Refunds",
      what: "tokens",
      used: 900,
      allowed: 1000,
      ...changes,
    }) as Alert;
  expect(describeAlert(alert({}))).toBe("Asha: limit “Each person”");
  expect(describeAlert(alert({ subject: "" }))).toBe("Everybody together: limit “Each person”");
  expect(describeAlert(alert({ name: "" }))).toBe("The budget of Refunds");
  expect(describeUse(alert({}))).toBe("900 of 1,000 tokens");
  expect(describeUse(alert({ what: "money", used: 90 * RUPEE, allowed: 100 * RUPEE }))).toBe("₹90.00 of ₹100.00");
});
