import { expect, test } from "vitest";

import { isOpen, readNext, signInAddress } from "@/session/doors";

test("only few pages are open", () => {
  expect(["/sign-in", "/health", "/support"].map(isOpen)).toEqual([true, true, true]);
  expect(
    ["/", "/teams/1/overview", "/new-password", "/sign-in/more", "/healthy", "/support/teams"].map(isOpen),
  ).not.toContain(true);
});

test("after signing in, people arrive where they wanted to go", () => {
  expect(signInAddress("/teams/1/traces?only=errors")).toBe("/sign-in?next=%2Fteams%2F1%2Ftraces%3Fonly%3Derrors");
  expect(readNext("/teams/1/traces?only=errors")).toBe("/teams/1/traces?only=errors");
  expect(signInAddress("/")).toBe("/sign-in");
});

test.each([
  "https://evil.example/teams",
  "//evil.example",
  "/\\evil.example",
  "javascript:alert(1)",
  "teams/1",
  "",
  null,
  undefined,
])("%s is not a page of ours", (next) => {
  expect(readNext(next)).toBe("/");
});
