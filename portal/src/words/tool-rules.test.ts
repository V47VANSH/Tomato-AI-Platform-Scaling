import { expect, test } from "vitest";

import { describeRule, readDemands, valuesOf, writeDemands } from "@/words/tool-rules";

test("demands on the values of a call", () => {
  const typed = "amount > 500\nbody.country != IN\nreason = it is late = yes";
  const read = readDemands(typed);
  expect(read).toEqual([
    { name: "amount", is: "over", value: "500" },
    { name: "body.country", is: "other", value: "IN" },
    { name: "reason", is: "equal", value: "it is late = yes" },
  ]);
  expect(writeDemands(read!)).toBe(typed);
  for (const wrong of ["amount", "amount >", "> 500", "amount >= 500"]) expect(readDemands(wrong)).toBeNull();
});

test("a rule in words", () => {
  const rule = { id: "1", name: "Refunds", outcome: "ask" as const, tools: [], effects: [], arguments: [] };
  expect(describeRule(rule)).toBe("all tools");
  const demands = [{ name: "amount", is: "over" as const, value: "500" }];
  expect(describeRule({ ...rule, tools: ["shop/*"], effects: ["write", "unknown"], arguments: demands })).toBe(
    "shop/*, if it changes or is unknown, if amount > 500",
  );
});

test("the values of a call", () => {
  expect(valuesOf({ arguments: '{"order":"TF-1","amount":5,"lines":[1]}' })).toEqual([
    ["order", "TF-1"],
    ["amount", "5"],
    ["lines", "[\n  1\n]"],
  ]);
});
