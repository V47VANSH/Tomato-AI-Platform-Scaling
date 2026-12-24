import { expect, test } from "vitest";

import { ago, clock, day, moment, shortDay } from "@/words/times";

test("times are those of India, where the budgets begin their day", () => {
  const time = "2026-06-01T19:05:09Z"; // 00:35 on the next day in India
  expect(moment(time)).toBe("2 Jun 2026, 00:35:09");
  expect(day(time)).toBe("2 Jun 2026");
  expect(shortDay(time)).toBe("2 Jun");
  expect(clock(time)).toBe("00:35");
  expect(clock(time, true)).toBe("00:35:09");
});

const noon = Date.parse("2026-06-01T12:00:00Z");

test.each([
  [-5, "0 s ago"], // two computers never agree exactly
  [59, "59 s ago"],
  [60, "1 min ago"],
  [3 * 3600, "3 h ago"],
  [24 * 3600, "1 day ago"],
  [3 * 86_400, "3 days ago"],
  [40 * 86_400, "22 Apr 2026"],
])("%i seconds before now", (seconds, text) => {
  expect(ago(new Date(noon - seconds * 1000).toISOString(), noon)).toBe(text);
});
