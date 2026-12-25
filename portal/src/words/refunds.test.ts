import { expect, test } from "vitest";

import { describeRules, readRefundRules, USUAL_REFUND_RULES } from "@/words/refunds";

const typed = {
  most_for_an_order: "500",
  most_for_a_customer: "1,000",
  most_for_an_agent: "₹ 20,000",
  ceiling: "5000",
};

function fill(values: Record<string, string>): FormData {
  const form = new FormData();
  for (const [name, value] of Object.entries(values)) form.set(name, value);
  return form;
}

test("the rules are read as somebody types them", () => {
  expect(readRefundRules(fill({ ...typed, days: "2" }))).toEqual(USUAL_REFUND_RULES);
  expect(readRefundRules(fill({ ...typed, days: "soon" }))).toBeNull();
  expect(readRefundRules(fill({ ...typed, ceiling: "a lot", days: "2" }))).toBeNull();
  expect(readRefundRules(fill({ days: "2" }))).toBeNull();
});

test("the rules in one sentence", () => {
  expect(describeRules(USUAL_REFUND_RULES)).toContain("up to ₹500 for an order, ₹1,000 to a customer and ₹20,000");
  expect(describeRules({ ...USUAL_REFUND_RULES, days: 1 })).toContain("later than one day after");
});
