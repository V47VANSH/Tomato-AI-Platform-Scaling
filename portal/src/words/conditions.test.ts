import { expect, test } from "vitest";

import { describeConditions, readConditions } from "@/words/conditions";

const SUBJECTS = ["application", "model"] as const;

test("a known name is a subject, and every other one a label", () => {
  const found = readConditions("model = a, b\nregion = south\nlabel model = mine", SUBJECTS);
  if ("problem" in found) throw new Error(found.problem);
  expect(found.read).toEqual([
    { about: "model", label: "", values: ["a", "b"] },
    { about: "label", label: "region", values: ["south"] },
    { about: "label", label: "model", values: ["mine"] },
  ]);
  expect(describeConditions(found.read)).toEqual(["model = a, b", "region = south", "label model = mine"]);
});

test("a line without a value is a mistake", () => {
  expect(readConditions("region", SUBJECTS)).toHaveProperty("problem");
  expect(readConditions("", SUBJECTS)).toEqual({ read: [] });
});
