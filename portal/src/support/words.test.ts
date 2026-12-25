import { expect, test } from "vitest";

import type { Refund, Turn } from "@/support/desk";
import { isWaiting, putTogether } from "@/support/words";

const turn = (id: string, asked_at: string, status: Turn["status"] = "done"): Turn => ({
  id,
  question: "?",
  answer: "!",
  status,
  asked_at,
});
const refund = (id: string, created_at: string, status: Refund["status"] = "paid"): Refund => ({
  id,
  order_number: "TOM-1",
  items: ["Raita"],
  amount_micro_inr: 60_000_000,
  status,
  why: "",
  note: "",
  created_at,
});

test("each refund stands below the question that led to it", () => {
  const turns = [turn("a", "2026-01-01T10:00:00Z"), turn("b", "2026-01-01T10:05:00Z")];
  const refunds = [refund("1", "2026-01-01T10:00:03Z"), refund("2", "2026-01-01T10:05:00Z")];
  const found = putTogether({ turns, refunds }).map((piece) => piece.refunds.map((one) => one.id));
  expect(found).toEqual([["1"], ["2"]]);
});

test("the page looks again only while something can change", () => {
  const done = turn("a", "2026-01-01T10:00:00Z");
  expect(isWaiting({ turns: [], refunds: [] })).toBe(false);
  expect(isWaiting({ turns: [done], refunds: [refund("1", done.asked_at)] })).toBe(false);
  expect(isWaiting({ turns: [{ ...done, status: "working" }], refunds: [] })).toBe(true);
  expect(isWaiting({ turns: [done], refunds: [refund("1", done.asked_at, "waiting")] })).toBe(true);
});
