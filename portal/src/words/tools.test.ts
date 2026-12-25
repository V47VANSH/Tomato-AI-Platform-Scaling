import { expect, test } from "vitest";

import { exampleOf } from "@/words/tools";

test("an example has every argument that a tool wants, and no other", () => {
  const properties = {
    id: { type: "string" },
    count: { type: "integer" },
    size: { enum: ["small"] },
    note: { type: "string" },
  };
  const example = exampleOf({ type: "object", properties, required: ["id", "count", "size"] });
  expect(JSON.parse(example)).toEqual({ id: "", count: 0, size: "small" });
  expect(exampleOf(null)).toBe("{}");
});
