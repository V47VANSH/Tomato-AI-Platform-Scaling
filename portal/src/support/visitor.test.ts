import { expect, test } from "vitest";

import { readVisitor, visitorCookie } from "@/support/visitor";

const asha = { customer: "019b0000-0000-7000-8000-000000000001", who: "asha" };

test("a visitor is known again", () => {
  const cookie = visitorCookie(asha, "our key", true);
  expect(readVisitor(cookie.value, "our key")).toEqual(asha);
  expect(cookie).toMatchObject({ httpOnly: true, secure: true, path: "/support" });
});

test("nobody becomes another customer by changing the cookie", () => {
  const [content, signature] = visitorCookie(asha, "our key", false).value.split(".");
  const other = Buffer.from(JSON.stringify({ ...asha, customer: "2" })).toString("base64url");
  for (const wrong of [`${other}.${signature}`, `${content}.${signature}x`, `${content}.`, content, "", undefined]) {
    expect(readVisitor(wrong, "our key")).toBeNull();
  }
  expect(readVisitor(`${content}.${signature}`, "another key")).toBeNull();
});
