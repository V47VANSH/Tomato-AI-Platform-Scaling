import { expect, test } from "vitest";

import { stateOfAgent, whenOf, writeAgentCode } from "@/words/agents";

test.each([
  [[1, 2, 3, 4, 5, 6, 7], "Every day at 08:00"],
  [[1, 2, 3, 4, 5], "Monday to Friday at 08:00"],
  [[1, 3, 5], "Monday, Wednesday and Friday at 08:00"],
  [[7], "Sunday at 08:00"],
])("the days %j", (days, words) => {
  expect(whenOf({ days, at_time: "08:00:00" })).toBe(words);
});

test("switched off counts more than anything else", () => {
  const agent = { is_disabled: true, is_live: true, runs_elsewhere: true };
  expect(stateOfAgent(agent).word).toBe("switched off");
  expect(stateOfAgent({ ...agent, is_disabled: false }).word).toBe("runs elsewhere");
  expect(stateOfAgent({ ...agent, is_disabled: false, runs_elsewhere: false }).word).toBe("live");
});

test("no code contains a key", () => {
  for (const code of Object.values(writeAgentCode("https://ai.example", "news"))) {
    expect(code).toContain("https://ai.example/v1/agents");
    expect(code).toContain("TOMATO_API_KEY");
  }
});
