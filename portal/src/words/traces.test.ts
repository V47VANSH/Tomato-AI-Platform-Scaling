import { expect, test } from "vitest";

import { judge, judgeAttempt } from "@/words/traces";

test.each([
  [200, null, "answered", "good"],
  [429, "budget_exceeded", "budget exceeded", "warning"],
  [400, "blocked_topic", "blocked topic", "warning"],
  [503, "all_providers_failed", "all providers failed", "bad"],
  // A stream begins with 200 before it can go wrong.
  [200, "stream_broken", "stream broken", "bad"],
])("status %i with %s", (status_code, error_code, word, tone) => {
  expect(judge({ status_code, error_code })).toEqual({ word, tone });
});

test("an outcome that is newer than the console is still shown", () => {
  expect(judgeAttempt({ outcome: "timeout" })).toEqual({ word: "took too long", tone: "bad" });
  expect(judgeAttempt({ outcome: "moved_to_the_moon" })).toEqual({ word: "moved to the moon", tone: "neutral" });
});
