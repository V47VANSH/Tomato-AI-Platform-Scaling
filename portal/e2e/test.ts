import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";

import { SESSION_COOKIE, write } from "../src/session/cookie";
import { apiOf, FIRST_ADMIN, type Person, signIn } from "./platform";

type Parts = {
  admin: Person; // of the platform
  enter: (person: Person, path?: string) => Promise<void>; // open a page as somebody who is signed in
};

export const test = base.extend<Parts>({
  admin: async ({}, use) => {
    const { session, id } = await signIn(FIRST_ADMIN.email, FIRST_ADMIN.password);
    await use({ ...FIRST_ADMIN, id, name: "admin", session, api: apiOf(session) });
  },
  enter: async ({ page, baseURL }, use) => {
    await use(async (person, path = "/") => {
      await page.context().addCookies([{ name: SESSION_COOKIE, value: write(person.session), url: baseURL! }]);
      await page.goto(path);
    });
  },
});

export { expect };

/** What a machine can find of what keeps people out: contrast, missing names, wrong order (WCAG 2.2, A and AA). */
export async function expectEverybodyCanUse(page: Page): Promise<void> {
  await expect(page).toHaveTitle(/\S/); // between two pages there is none for a few milliseconds
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const found = violations.map((one) => `${one.help}: ${one.nodes.map((node) => node.html).join("  ")}`);
  expect(found).toEqual([]);
}
