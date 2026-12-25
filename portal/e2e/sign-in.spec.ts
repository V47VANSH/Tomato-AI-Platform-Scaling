import { readSession, SESSION_COOKIE } from "../src/session/cookie";
import { FIRST_ADMIN, makeAccount, makePerson, makeTeam, must, PASSWORD } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";

test("somebody signs in and arrives where they wanted to go", async ({ page, admin }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await page.goto(`/teams/${team.id}/overview?span=week`);
  await expect(page).toHaveURL(/\/sign-in/);
  await page.getByLabel("Email").fill(owner.email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(`/teams/${team.id}/overview?span=week`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Overview");
});

test("a wrong password says so, keeps the email, and does not tell whether there is an account", async ({ page }) => {
  await page.goto("/sign-in");
  for (const email of [FIRST_ADMIN.email, "nobody@tomato.example"]) {
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill("not the right one");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("main").getByRole("alert")).toHaveText("This email and password do not fit together.");
    await expect(page.getByLabel("Email")).toHaveValue(email);
  }
});

test("the page cannot be used to send people to another website", async ({ page }) => {
  await page.goto("/sign-in?next=//evil.example/console");
  await page.getByLabel("Email").fill(FIRST_ADMIN.email);
  await page.getByLabel("Password").fill(FIRST_ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/teams\/.*\/overview$/);
});

test("signing in works before the page's scripts are there", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(FIRST_ADMIN.email);
  await page.getByLabel("Password").fill(FIRST_ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/teams\/.*\/overview$/);
  expect(page.url()).not.toContain("password");
  await context.close();
});

test("whoever got a temporary password has to choose their own first", async ({ page, admin }) => {
  const person = await makeAccount(admin.api, "Ravi");
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(person.email);
  await page.getByLabel("Password").fill(person.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Choose a new password" })).toBeVisible();

  await page.getByLabel("New password").fill(PASSWORD);
  await page.getByLabel("The same again").fill("four easy little birds");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("The two passwords are not the same.");

  await page.getByLabel("The same again").fill(PASSWORD);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("but you are in no team")).toBeVisible();
});

test("a disabled account sees nothing", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const second = await makePerson(admin.api, "Meera");
  const path = { team_id: team.id, person_id: second.id };
  must(await admin.api.PUT("/api/platform/teams/{team_id}/admins/{person_id}", { params: { path } }));
  const params = { path: { person_id: owner.id } };
  must(await admin.api.POST("/api/platform/accounts/{person_id}/disable", { params }));
  await enter(owner);
  await expect(page.getByText("Your account is disabled.")).toBeVisible();
});

test("after signing out, the way back is closed, also for somebody who kept a copy", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/overview`);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL("/sign-in");
  await page.goto(`/teams/${team.id}/overview`);
  await expect(page).toHaveURL(/\/sign-in/);

  const old = { ...owner.session, endsAt: 0 }; // so the console tries to renew it
  await enter({ ...owner, session: old }, `/teams/${team.id}/overview`);
  await expect(page).toHaveURL(/\/sign-in/);
});

test("no script on a page can reach the session", async ({ page }) => {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(FIRST_ADMIN.email);
  await page.getByLabel("Password").fill(FIRST_ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Overview");

  const cookie = (await page.context().cookies()).find((one) => one.name === SESSION_COOKIE);
  const session = readSession(cookie?.value);
  expect(cookie).toMatchObject({ httpOnly: true, sameSite: "Lax" });
  expect(session).not.toBeNull();
  expect(await page.evaluate(() => document.cookie)).toBe("");
  expect(await page.content()).not.toContain(session!.accessToken);
  expect(await page.content()).not.toContain(session!.renewWith);
});

test("another team looks like one that does not exist", async ({ page, admin, enter }) => {
  const mine = await makeTeam(admin.api, "Refunds");
  const other = await makeTeam(admin.api, "Search");
  for (const id of [other.team.id, "01a2a9b2-0000-7000-8000-000000000000"]) {
    await enter(mine.owner, `/teams/${id}/overview`);
    await expect(page.getByText("There is no such page")).toBeVisible();
    await expect(page.locator("body")).not.toContainText("Search");
  }
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`everybody can use the sign-in page and the frame, ${colorScheme}`, async ({ page, admin, enter }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto("/sign-in");
    await expectEverybodyCanUse(page);
    await enter(admin);
    await expect(page.getByRole("navigation", { name: "Pages" })).toBeVisible();
    await expectEverybodyCanUse(page);
  });
}

test("on a phone the menu is behind a button", async ({ page, admin, enter }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await enter(admin);
  await expect(page.getByRole("navigation", { name: "Pages" })).toBeHidden();
  await page.getByRole("button", { name: "Open the menu" }).click();
  await expect(page.getByRole("navigation", { name: "Pages" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
});

test("no page is wider than a phone", async ({ page, admin, enter }) => {
  const { owner } = await makeTeam(admin.api, "Refunds");
  for (const person of [owner, admin]) {
    await page.setViewportSize({ width: 1280, height: 800 });
    await enter(person);
    const menu = page.getByRole("navigation", { name: "Pages" }).getByRole("link");
    const pages = await menu.evaluateAll((links) => links.map((link) => (link as HTMLAnchorElement).href));
    expect(pages.length).toBeGreaterThan(3);
    await page.setViewportSize({ width: 360, height: 800 });
    for (const address of pages) {
      await page.goto(address);
      expect(await page.evaluate(() => document.documentElement.scrollWidth), address).toBe(360);
    }
  }
});

test("the chosen colours stay", async ({ page, admin, enter }) => {
  await enter(admin);
  await page.getByRole("button", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Like the system" }).click();
  await expect(page.locator("html")).not.toHaveAttribute("data-theme");
});
