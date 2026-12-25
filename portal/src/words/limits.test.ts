import { expect, test } from "vitest";

import { describeAmounts, nearest } from "@/words/limits";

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
