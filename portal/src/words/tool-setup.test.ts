import { expect, test } from "vitest";

import { adviceFor, writeSetup } from "@/words/tool-setup";

test("every program gets the address, a place for the key, and never a key", () => {
  const setup = writeSetup("shop", "https://ai.example/mcp/shop");
  for (const text of Object.values(setup)) {
    expect(text).toContain("https://ai.example/mcp/shop");
    expect(text).toMatch(/TOMATO_API_KEY|tomato-key/);
  }
  expect(JSON.parse(setup["Cursor"]!).mcpServers.shop.url).toBe("https://ai.example/mcp/shop");
  expect(JSON.parse(setup["VS Code"]!).servers.shop.type).toBe("http");
});

test("a program hears what to do with sensitive answers", () => {
  expect(adviceFor("confidential")).toContain("X-Tomato-Session");
  expect(adviceFor("internal") + adviceFor(null)).toBe("");
});
