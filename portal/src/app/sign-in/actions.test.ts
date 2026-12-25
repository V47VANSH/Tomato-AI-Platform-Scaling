import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { signInHere } from "@/app/sign-in/actions";

const set = vi.fn();
vi.mock("next/headers", () => ({ cookies: async () => ({ set }), headers: async () => new Headers() }));
vi.mock("next/navigation", () => ({
  redirect: (address: string) => {
    throw new Error(`go to ${address}`); // so does the real one: nothing after it runs
  },
}));

const SESSION = { access_token: "token-of-asha", refresh_token: "renews", expires_at: 2_000_000_000 };

beforeEach(() => {
  vi.stubEnv("SUPABASE_URL", "http://login.example");
  vi.stubEnv("SUPABASE_PUBLISHABLE_KEY", "public");
  vi.stubEnv("CONTROL_PLANE_URL", "http://control-plane.example");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  set.mockClear();
});

function form(next: string): FormData {
  const filled = new FormData();
  for (const [name, value] of Object.entries({ email: "asha@tomato.example", password: "a password", next })) {
    filled.set(name, value);
  }
  return filled;
}

/** Answers both services, and writes down who was asked for what, and in whose name. */
function listen(answerOfControlPlane: () => Response): string[] {
  const asked: string[] = [];
  vi.stubGlobal("fetch", async (input: string | Request, init?: RequestInit) => {
    const request = new Request(input, init);
    asked.push(`${request.url} ${request.headers.get("Authorization") ?? ""}`.trim());
    return request.url.startsWith("http://login") ? Response.json(SESSION) : answerOfControlPlane();
  });
  return asked;
}

test("the account is opened before the page, because the first admin gets it by asking who they are", async () => {
  const asked = listen(() => Response.json({}));
  await expect(signInHere(null, form("/teams/7/overview"))).rejects.toThrow("go to /teams/7/overview");
  expect(asked).toEqual([
    "http://login.example/auth/v1/token?grant_type=password",
    "http://control-plane.example/api/me Bearer token-of-asha",
  ]);
  expect(set).toHaveBeenCalledOnce();
});

test("without a control plane people still get to the page, which tells them", async () => {
  listen(() => {
    throw new TypeError("fetch failed");
  });
  await expect(signInHere(null, form("/"))).rejects.toThrow("go to /");
  expect(set).toHaveBeenCalledOnce();
});
