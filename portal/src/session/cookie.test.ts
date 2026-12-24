import { expect, test } from "vitest";

import { readSession, sessionCookie, write } from "@/session/cookie";

const session = { accessToken: "a.b.c", renewWith: "again", endsAt: 1_800_000_000 };

test("what is written can be read again", () => {
  expect(readSession(write(session))).toEqual(session);
});

test("a script on the page and another website cannot use the session", () => {
  expect(sessionCookie(session, true)).toMatchObject({ httpOnly: true, sameSite: "lax", secure: true, path: "/" });
});

test("without https the browser would throw a secure cookie away", () => {
  expect(sessionCookie(session, false).secure).toBe(false);
});

const encode = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64url");

test.each([
  ["nothing", undefined],
  ["an empty text", ""],
  ["no JSON", "hello"],
  ["null", encode(null)],
  ["a list", encode([1])],
  ["no token", encode({ ...session, accessToken: undefined })],
  ["a token that is a number", encode({ ...session, accessToken: 1 })],
  ["nothing to renew it with", encode({ ...session, renewWith: null })],
  ["an end that is a text", encode({ ...session, endsAt: "tomorrow" })],
])("%s is not a session", (_, text) => {
  expect(readSession(text)).toBeNull();
});
