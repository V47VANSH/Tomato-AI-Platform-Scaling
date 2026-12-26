import { afterEach, beforeEach, expect, test, vi } from "vitest";

const SESSION = { access_token: "token", refresh_token: "renews", expires_at: 2_000_000_000 };
const asked: unknown[] = [];

beforeEach(() => {
  vi.resetModules(); // it counts the sign-ins of the last minute
  vi.stubEnv("SUPABASE_URL", "http://login.example");
  vi.stubEnv("SUPABASE_PUBLISHABLE_KEY", "public");
  vi.stubEnv("TOMATO_VISITOR_EMAILS", "looks@demo.example, works@demo.example");
  vi.stubEnv("TOMATO_VISITOR_PASSWORD", "a password");
  vi.stubGlobal("fetch", async (_: string, init: RequestInit) => {
    asked.push(JSON.parse(String(init.body)));
    return Response.json(SESSION);
  });
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  asked.length = 0;
});

test("each button signs in with its own account", async () => {
  const { signInAsVisitor } = await import("@/session/visitors");
  for (const visitor of ["platform", "team"]) expect((await signInAsVisitor(visitor)).kind).toBe("session");
  expect(asked).toEqual([
    { email: "looks@demo.example", password: "a password" },
    { email: "works@demo.example", password: "a password" },
  ]);
});

test("nobody can ask for another account", async () => {
  const { signInAsVisitor } = await import("@/session/visitors");
  for (const wish of ["admin@tomato.example", "", null, "constructor"]) {
    expect(await signInAsVisitor(wish)).toEqual({ kind: "refused" });
  }
  expect(asked).toEqual([]);
});

test.each(["TOMATO_VISITOR_EMAILS", "TOMATO_VISITOR_PASSWORD"])("without %s it is closed", async (name) => {
  vi.stubEnv(name, "");
  const { signInAsVisitor } = await import("@/session/visitors");
  expect(await signInAsVisitor("team")).toEqual({ kind: "refused" });
  expect(asked).toEqual([]);
});

test("pressing it again and again does not use up the sign-ins of the employees", async () => {
  vi.useFakeTimers();
  const { signInAsVisitor } = await import("@/session/visitors");
  for (let time = 0; time < 20; time++) expect((await signInAsVisitor("team")).kind).toBe("session");
  expect(await signInAsVisitor("team")).toEqual({ kind: "too often" });
  expect(asked).toHaveLength(20);
  vi.advanceTimersByTime(60_001);
  expect((await signInAsVisitor("team")).kind).toBe("session");
});
