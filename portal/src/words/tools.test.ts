import { expect, test } from "vitest";

import type { ToolInServer, ToolServer } from "@/control-plane/schema";
import { exampleOf, stateOfServer, stateOfTool, works } from "@/words/tools";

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

const tool = (changes: Partial<ToolInServer>) =>
  ({ is_gone: false, enabled: true, is_approved: true, ...changes }) as ToolInServer;

test("a tool counts as working only if it is there, switched on and approved", () => {
  expect(works(tool({}))).toBe(true);
  for (const [changes, word] of [
    [{ is_gone: true }, "gone from its server"],
    [{ enabled: false }, "off"],
    [{ is_approved: false }, "not approved yet"],
  ] as const) {
    expect(stateOfTool(tool(changes)).word).toBe(word);
    expect(works(tool(changes))).toBe(false);
  }
});

test("a server says what somebody has to know first", () => {
  const word = (changes: Partial<ToolServer>) =>
    stateOfServer({ enabled: true, kind: "remote", is_approved: true, tools: [tool({})], ...changes } as ToolServer)
      .word;
  expect(word({})).toBe("on");
  expect(word({ waiting_request: "a request", enabled: false } as Partial<ToolServer>)).toBe("waits for approval");
  expect(word({ enabled: false })).toBe("switched off");
  expect(word({ is_approved: false })).toBe("not approved yet");
  expect(word({ kind: "virtual", is_approved: false })).toBe("on"); // it only shows tools that other servers have
  expect(word({ tools: [tool({}), tool({ is_approved: false })] })).toBe("has tools without approval");
});
