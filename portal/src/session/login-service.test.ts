import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { renew, signIn, signOut } from "@/session/login-service";

const session = { accessToken: "a.b.c", renewWith: "again", endsAt: 1_800_000_000 };
const given = { access_token: "a.b.c", refresh_token: "again", expires_at: 1_800_000_000, user: { id: "1" } };
const fetched = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubEnv("SUPABASE_URL", "http://login.example/");
  vi.stubEnv("SUPABASE_PUBLISHABLE_KEY", "publishable");
  vi.stubGlobal("fetch", fetched.mockReset());
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

test("somebody signs in", async () => {
  fetched.mockResolvedValue(Response.json(given));
  expect(await signIn("asha@tomato.example", "four easy little words")).toEqual({ kind: "session", session });

  const [address, sent] = fetched.mock.calls[0]!;
  expect(address).toBe("http://login.example/auth/v1/token?grant_type=password");
  expect(sent?.headers).toMatchObject({ apikey: "publishable" });
  expect(JSON.parse(String(sent?.body))).toEqual({ email: "asha@tomato.example", password: "four easy little words" });
});

test("a session is renewed", async () => {
  fetched.mockResolvedValue(Response.json(given));
  expect(await renew(session)).toEqual({ kind: "session", session });

  const [address, sent] = fetched.mock.calls[0]!;
  expect(address).toBe("http://login.example/auth/v1/token?grant_type=refresh_token");
  expect(JSON.parse(String(sent?.body))).toEqual({ refresh_token: "again" });
});

test.each([
  [400, "refused"],
  [401, "refused"],
  [403, "refused"],
  [422, "refused"],
  [429, "too often"],
  [500, "away"],
  [503, "away"],
])("status %i means %s", async (status, kind) => {
  fetched.mockResolvedValue(Response.json({ msg: "no" }, { status }));
  expect(await signIn("asha@tomato.example", "wrong")).toEqual({ kind });
});

test("a login service that cannot be reached is away, and nobody typed a wrong password", async () => {
  fetched.mockRejectedValue(new TypeError("fetch failed"));
  expect(await signIn("asha@tomato.example", "right")).toEqual({ kind: "away" });
});

test("an answer that is not JSON does not stop the console", async () => {
  fetched.mockResolvedValue(new Response("<html>paused</html>"));
  expect(await renew(session)).toEqual({ kind: "away" });
});

test("signing out ends the session at the login service, and only this one", async () => {
  fetched.mockResolvedValue(new Response(null, { status: 204 }));
  await signOut(session);
  const [address, sent] = fetched.mock.calls[0]!;
  expect(address).toBe("http://login.example/auth/v1/logout?scope=local");
  expect(sent?.headers).toMatchObject({ Authorization: "Bearer a.b.c" });
});

test("people can leave while the login service is away", async () => {
  fetched.mockRejectedValue(new TypeError("fetch failed"));
  await expect(signOut(session)).resolves.toBeUndefined();
});
