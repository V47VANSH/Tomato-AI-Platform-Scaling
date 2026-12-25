import { expect, test } from "vitest";

import type { Rules } from "@/control-plane/schema";
import { describeRules, NO_RULES, readRules, writeRules } from "@/words/route-rules";

const EMPTY: Rules = {
  tries: null,
  pause_ms: null,
  first_word_ms: null,
  go_on_after: [],
  is_never_stand_in: false,
  settings: {},
  headers: {},
  only_for: [],
};

const FULL: Rules = {
  tries: 1,
  pause_ms: 250,
  first_word_ms: 5000,
  go_on_after: [400, 422],
  is_never_stand_in: true,
  settings: { temperature: 0.2, reasoning_effort: "low", stop: ["a = b"], user: "7" },
  headers: { "X-Region": "south: 1" },
  only_for: [
    { about: "application", label: "", values: ["support", "billing"] },
    { about: "label", label: "region", values: ["south"] },
    { about: "label", label: "application", values: ["x"] },
  ],
};

test("what was typed comes back as it was", () => {
  expect(readRules(NO_RULES)).toEqual(EMPTY);
  expect(writeRules(EMPTY)).toEqual(NO_RULES);
  expect(readRules(writeRules(FULL))).toEqual(FULL);
});

test.each([
  [{ tries: "two" }, "Tries"],
  [{ pause: "0.5" }, "Pause"],
  [{ goOnAfter: "400 or 422" }, "Errors"],
  [{ settings: "temperature 0.2" }, "setting"],
  [{ settings: "seed = 1\nseed = 2" }, "setting"],
  [{ headers: "X-Region" }, "header"],
  [{ onlyFor: "region =" }, "condition"],
])("%o is explained", (texts, reason) => {
  expect(readRules({ ...NO_RULES, ...texts })).toEqual({ problem: expect.stringContaining(reason) });
});

test("in a few words", () => {
  expect(describeRules(EMPTY)).toEqual([]);
  expect(
    describeRules({ ...EMPTY, tries: 1, only_for: FULL.only_for.slice(0, 2), settings: { temperature: 0.2 } }),
  ).toEqual(["only for application = support, billing", "only for region = south", "1 try", "temperature = 0.2"]);
});
