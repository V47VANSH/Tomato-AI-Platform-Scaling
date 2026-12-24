import { NextRequest } from "next/server";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { proxy } from "@/proxy";
import { readSession, SESSION_COOKIE, write } from "@/session/cookie";
import type { Session } from "@/session/login-service";

const now = new Date("2026-06-01T12:00:00Z");
const inSeconds = (seconds: number) => now.getTime() / 1000 + seconds;
const loginService = vi.fn<typeof fetch>();
let number = 0;

beforeEach(() => {
  vi.useFakeTimers({ now });
  vi.stubEnv("SUPABASE_URL", "http://login.example");
  vi.stubEnv("SUPABASE_PUBLISHABLE_KEY", "publishable");
  vi.stubGlobal("fetch", loginService.mockReset());
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function makeSession(endsIn: number): Session {
  return { accessToken: "old", renewWith: `once-${++number}`, endsAt: inSeconds(endsIn) };
}

function visit(path: string, session?: Session, options: { method?: string; headers?: Record<string, string> } = {}) {
  const headers = new Headers(options.headers);
  if (session) headers.set("cookie", `${SESSION_COOKIE}=${write(session)}`);
  return proxy(new NextRequest(`http://console.example${path}`, { method: options.method, headers }));
}

function newSession() {
  return Response.json({ access_token: "new", refresh_token: "next", expires_at: inSeconds(3600) });
}

/** The session that the page behind the proxy gets to see. */
function handedOn(answer: Response): Session | null {
  const cookies = answer.headers.get("x-middleware-request-cookie") ?? "";
  return readSession(cookies.split(`${SESSION_COOKIE}=`)[1]?.split(";")[0]);
}

const isLetThrough = (answer: Response) => answer.headers.get("x-middleware-next") === "1";

test("a page without a session leads to the sign-in page, and remembers where they wanted to go", async () => {
  const answer = await visit("/teams/1/traces?only=errors");
  expect(answer.status).toBe(307);
  expect(answer.headers.get("location")).toBe(
    "http://console.example/sign-in?next=%2Fteams%2F1%2Ftraces%3Fonly%3Derrors",
  );
});

test("a cookie that is no session counts as none", async () => {
  const answer = await visit("/teams/1/traces", undefined, { headers: { cookie: `${SESSION_COOKIE}=hello` } });
  expect(answer.status).toBe(307);
});

test.each(["/sign-in", "/health"])("%s is open", async (path) => {
  expect(isLetThrough(await visit(path))).toBe(true);
});

test("a form or a script is not led away: the code behind it answers", async () => {
  expect(isLetThrough(await visit("/teams/1/people", undefined, { method: "POST" }))).toBe(true);
  expect(isLetThrough(await visit("/api/playground"))).toBe(true);
});

test("a session with enough time left is used as it is", async () => {
  const answer = await visit("/teams/1/overview", makeSession(61));
  expect(isLetThrough(answer)).toBe(true);
  expect(answer.headers.get("set-cookie")).toBeNull();
  expect(loginService).not.toHaveBeenCalled();
});

test("a session that is ending is renewed, for this page and for the next ones", async () => {
  loginService.mockResolvedValue(newSession());
  const answer = await visit("/teams/1/overview", makeSession(59));
  expect(handedOn(answer)?.accessToken).toBe("new");
  expect(answer.headers.get("set-cookie")).toContain("HttpOnly");
  expect(answer.headers.get("set-cookie")).not.toContain("Secure");
});

test("behind https the new cookie is only for https", async () => {
  loginService.mockResolvedValue(newSession());
  const answer = await visit("/teams/1/overview", makeSession(0), { headers: { "x-forwarded-proto": "https" } });
  expect(answer.headers.get("set-cookie")).toContain("Secure");
});

test("a page that asks for five things renews its session once", async () => {
  loginService.mockResolvedValue(newSession());
  const session = makeSession(0);
  const answers = await Promise.all([1, 2, 3, 4, 5].map(() => visit("/teams/1/overview", session)));
  expect(answers.map((answer) => handedOn(answer)?.accessToken)).toEqual(Array(5).fill("new"));
  expect(loginService).toHaveBeenCalledTimes(1);
});

test("a session that somebody ended leads to the sign-in page, which forgets it", async () => {
  loginService.mockImplementation(async () => Response.json({ msg: "no" }, { status: 400 }));
  const session = makeSession(0);
  expect((await visit("/teams/1/overview", session)).status).toBe(307);
  const answer = await visit("/sign-in", session);
  expect(answer.headers.get("set-cookie")).toContain(`${SESSION_COOKIE}=;`);
});

test("while the login service is away, the old session is still tried", async () => {
  loginService.mockRejectedValue(new TypeError("fetch failed"));
  const answer = await visit("/teams/1/overview", makeSession(30));
  expect(handedOn(answer)?.accessToken).toBe("old");
  expect(answer.headers.get("set-cookie")).toBeNull();
});

test("only scripts with the number of this answer run, and no two answers have the same", async () => {
  const rules = await Promise.all(
    [1, 2].map(async () => (await visit("/sign-in")).headers.get("content-security-policy")!),
  );
  const numbers = rules.map((rule) => /'nonce-([\w-]{36})'/.exec(rule)?.[1]); // 'nonce-0f8b…'
  expect(numbers[0]).toBeTruthy();
  expect(numbers[0]).not.toBe(numbers[1]);
  expect(rules[0]).toContain("script-src 'self' 'nonce-");
  expect(rules[0]).not.toContain("unsafe-eval");
  expect(rules[0]).toContain("frame-ancestors 'none'");
});

test("nothing about anybody is kept by a browser or a proxy on the way", async () => {
  for (const answer of [await visit("/sign-in"), await visit("/teams/1/overview")]) {
    expect(answer.headers.get("cache-control")).toBe("private, no-store");
    expect(answer.headers.get("x-frame-options")).toBe("DENY");
  }
});
