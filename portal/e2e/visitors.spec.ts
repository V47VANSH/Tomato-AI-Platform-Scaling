import { apiOf, join, makeTeam, must, PLATFORM, type Person, signIn, TEST_DOMAIN } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";

// The two of tests/test-hooks.env.
const LOOKS = `visitor-looks@${TEST_DOMAIN}`;
const WORKS = `visitor-works@${TEST_DOMAIN}`;
const PASSWORD = "four easy little visitors";

/** As an admin prepares it: a new account, and the password that stays. */
async function prepareVisitor(admin: Person, email: string, name: string): Promise<Person> {
  const made = must(await admin.api.POST("/api/platform/accounts", { body: { email, name } }));
  const first = await signIn(email, made.temporary_password);
  must(await apiOf(first.session).POST("/api/me/password", { body: { password: PASSWORD } }));
  const { session } = await signIn(email, PASSWORD);
  return { id: made.person_id, name, email, password: PASSWORD, session, api: apiOf(session) };
}

test("a visitor gets in with one click, sees no email of others, and cannot lock out the next one", async ({
  page,
  admin,
}) => {
  const { team, owner } = await makeTeam(admin.api, "Visitors");
  const looks = await prepareVisitor(admin, LOOKS, "Visitor");
  await join(admin, PLATFORM, looks, "Viewer");
  await join(owner, team, looks, "Viewer"); // to see there what a change does
  await join(owner, team, await prepareVisitor(admin, WORKS, "Visitor of a team"), "Developer");

  await page.goto("/sign-in");
  await expectEverybodyCanUse(page);
  expect(await page.content()).not.toContain(PASSWORD);
  expect(await page.content()).not.toContain(WORKS);

  await expect(page.getByRole("link", { name: "README of the code repository" })).toBeVisible();

  await page.getByRole("button", { name: "Work in one team" }).click();
  await expect(page).toHaveURL(`/teams/${team.id}/overview`);
  await page.goto("/new-password");
  await page.getByLabel("New password").fill("only I know this one");
  await page.getByLabel("The same again").fill("only I know this one");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("All visitors share this account");
  await page.goto("/");
  await page.getByRole("button", { name: "Sign out" }).click();

  await page.getByRole("button", { name: "Run the whole platform" }).click();
  await expect(page).toHaveURL(`/teams/${PLATFORM.id}/teams`);
  await page.goto(`/teams/${PLATFORM.id}/people`);
  await expect(page.getByRole("region", { name: "Table: Accounts" })).toContainText(owner.name);
  await expect(page.getByRole("main")).not.toContainText("@");
});
