import { expect, test } from "vitest";

import { nameSteps } from "@/app/teams/[team]/overview/steps";
import type { Overview } from "@/control-plane/schema";

function steps(begin: string, seconds: number, number: number) {
  const at = (place: number) => new Date(Date.parse(begin) + place * seconds * 1000).toISOString();
  const points = Array.from({ length: number }, (_, place) => ({ at: at(place) })) as Overview["points"];
  return nameSteps({ points, step_seconds: seconds });
}

test("minutes and hours are named by the clock", () => {
  expect(steps("2026-06-01T06:30:00Z", 60, 60)[59]).toEqual({ short: "12:59", long: "1 Jun, 12:59 to 13:00" });
  expect(steps("2026-06-01T06:30:00Z", 3600, 24)[0]).toEqual({ short: "12:00", long: "1 Jun, 12:00 to 13:00" });
});

test("parts of a day are named by the day, and pointing at them says which part", () => {
  expect(steps("2026-05-31T18:30:00Z", 6 * 3600, 28)[1]).toEqual({ short: "1 Jun", long: "1 Jun, 06:00 to 12:00" });
});

test("days are named by the day", () => {
  expect(steps("2026-05-31T18:30:00Z", 86_400, 30)[0]).toEqual({ short: "1 Jun", long: "1 Jun 2026" });
});
