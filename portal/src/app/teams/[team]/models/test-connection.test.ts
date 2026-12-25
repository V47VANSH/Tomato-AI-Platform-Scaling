import { beforeEach, expect, test, vi } from "vitest";

import { testConnection } from "@/app/teams/[team]/models/test-connection";

const askGateway = vi.hoisted(() => vi.fn());
const findTrace = vi.hoisted(() => vi.fn());
vi.mock("@/gateway/ask", () => ({ askGateway }));
vi.mock("@/gateway/find-trace", () => ({ findTrace }));
vi.mock("@/session/current", () => ({ currentSession: async () => ({}) }));

const answer = (status: number, body: object, servedBy = "") =>
  new Response(JSON.stringify(body), { status, headers: { "x-request-id": "1", "x-tomato-model": servedBy } });
const attempt = (model: string, outcome: string, status_code: number | null = null) => ({
  attempts: [{ model, outcome, status_code }],
});

beforeEach(() => findTrace.mockResolvedValue(null)); // the trace did not arrive in time

test("the model answers", async () => {
  askGateway.mockResolvedValue(answer(200, {}, "kitchen-model"));
  const { isGood, text } = await testConnection("a-team", "kitchen-model", "chat");
  expect(isGood).toBe(true);
  expect(text).toMatch(/^It answered in [\d.]+ ms\.$/); // "It answered in 3.2 ms."
});

test("another model answers in its place, which is no good answer", async () => {
  askGateway.mockResolvedValue(answer(200, {}, "another"));
  findTrace.mockResolvedValue(attempt("kitchen-model", "http_error", 503));
  const text = "It did not answer: answered with an error (503). another answered in its place.";
  expect(await testConnection("a-team", "kitchen-model", "chat")).toEqual({ isGood: false, text });
});

test("the same, and nobody knows why", async () => {
  askGateway.mockResolvedValue(answer(200, {}, "another"));
  const text = "It did not answer. another answered in its place.";
  expect(await testConnection("a-team", "kitchen-model", "chat")).toEqual({ isGood: false, text });
});

test("nobody answers", async () => {
  askGateway.mockResolvedValue(answer(502, { error: { message: "No model could answer." } }));
  expect(await testConnection("a-team", "kitchen-model", "chat")).toEqual({
    isGood: false,
    text: "No model could answer.",
  });
  findTrace.mockResolvedValue(attempt("kitchen-model", "timeout"));
  const text = "It did not answer: took too long.";
  expect(await testConnection("a-team", "kitchen-model", "chat")).toEqual({ isGood: false, text });
});

test("the gateway answers with something strange, or not at all", async () => {
  askGateway.mockResolvedValue(new Response("<html>", { status: 500 }));
  expect((await testConnection("a-team", "kitchen-model", "chat")).text).toBe("The gateway said 500.");
  askGateway.mockRejectedValue(new Error("connection refused"));
  expect((await testConnection("a-team", "kitchen-model", "chat")).text).toBe("The gateway did not answer.");
});
