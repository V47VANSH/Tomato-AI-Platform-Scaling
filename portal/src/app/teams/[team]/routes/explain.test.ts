import { expect, test, vi } from "vitest";

import { explain } from "@/app/teams/[team]/routes/explain";

const askGateway = vi.hoisted(() => vi.fn());
vi.mock("@/gateway/ask", () => ({ askGateway }));
vi.mock("@/session/current", () => ({ currentSession: async () => ({}) }));

function form(fields: Record<string, string>): FormData {
  const form = new FormData();
  for (const [name, value] of Object.entries(fields)) form.set(name, value);
  return form;
}

test("what somebody chose reaches the gateway", async () => {
  askGateway.mockResolvedValue(Response.json({ would_answer: "a" }));
  const fields = {
    model: "auto",
    data_level: "confidential",
    labels: "region=south",
    session: "order 7",
    with_tools: "on",
  };
  expect(await explain("a-team", null, form(fields))).toEqual({ explanation: { would_answer: "a" } });

  const [, team, question, , headers, address] = askGateway.mock.calls[0]!;
  expect([team, address, question.model, question.tools.length]).toEqual(["a-team", "/v1/explain", "auto", 1]);
  expect(headers).toEqual({
    "X-Tomato-Labels": "region=south",
    "X-Tomato-Data-Level": "confidential",
    "X-Tomato-Session": "order 7",
  });
});

test("nothing chosen sends no header, and no tools", async () => {
  askGateway.mockClear().mockResolvedValue(Response.json({}));
  await explain("a-team", null, form({ model: "auto" }));
  const [, , question, , headers] = askGateway.mock.calls[0]!;
  expect([headers, "tools" in question]).toEqual([{}, false]);
});

test("a problem in words", async () => {
  expect(await explain("a-team", null, form({ labels: "Stadt=München" }))).toHaveProperty("problem");
  askGateway.mockResolvedValue(Response.json({ error: { message: "Labels look different." } }, { status: 400 }));
  expect(await explain("a-team", null, form({}))).toEqual({ problem: "Labels look different." });
  askGateway.mockRejectedValue(new Error("connection refused"));
  expect(await explain("a-team", null, form({}))).toEqual({ problem: "The gateway did not answer." });
});
