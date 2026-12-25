import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, type Person, PLATFORM, TEST_SLUG } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");
const row = (page: Page, name: string) => page.getByRole("row", { name });
const newName = () => TEST_SLUG + Math.random().toString(36).slice(2, 10);

test("a team sees its models with prices, and tests one", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  await enter(owner, `/teams/${team.id}/models`);
  await expect(row(page, "mock-a-ok")).toContainText("₹");
  await expect(async () => {
    await page.getByRole("button", { name: "Test: mock-a-ok" }).click(); // the gateways know the team within a second
    await expect(row(page, "mock-a-ok").getByRole("status")).toContainText("It answered in", { timeout: 2_000 });
  }).toPass({ timeout: 15_000 });

  // The gateway would hide this failure from a caller. Whoever tests the model has to see it.
  await page.getByRole("button", { name: "Test: mock-a-error-500" }).click();
  await expect(row(page, "mock-a-error-500").getByRole("status")).toHaveText(
    "It did not answer: answered with an error (500). mock-a-ok answered in its place.",
    { timeout: 15_000 },
  );
});

test("a custom model: prepared, tried, approved by somebody else, and used by a team", async ({
  page,
  admin,
  enter,
}) => {
  const name = newName();
  await enter(admin, `/teams/${PLATFORM.id}/models`);
  await page.getByRole("button", { name: "New custom model" }).click();
  await dialog(page).getByLabel("Name", { exact: true }).fill(name);
  await dialog(page).getByLabel("Address").fill("http://169.254.169.254/latest");
  await dialog(page).getByLabel("Its name on that server").fill("mock-ok");
  await dialog(page).getByLabel("Key of the server").fill("a-key-nobody-may-see");
  await dialog(page).getByLabel("Longest conversation, in tokens").fill("131,072");
  await dialog(page).getByLabel("₹ for a million tokens read").fill("8.50");
  await dialog(page).getByLabel("₹ for a million written").fill("25");
  await dialog(page).getByLabel("It can use tools").check();
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toBeVisible(); // the address where a cloud keeps its secrets
  await dialog(page).getByLabel("Address").fill("http://mock-provider:8900/v1");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page)).toBeHidden();

  const custom = page.getByRole("region", { name: "Custom models", exact: true });
  const line = custom.getByRole("row", { name });
  await expect(line).toContainText("only the Platform team");
  await expect(line).toContainText("₹8.5 and ₹25");
  await expect(page.locator("body")).not.toContainText("a-key-nobody-may-see");
  await expect(async () => {
    await page.getByRole("button", { name: `Test: ${name}` }).click(); // the gateways know it within a second
    await expect(page.getByRole("status").filter({ hasText: "It answered in" })).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 15_000 });

  await custom.getByRole("button", { name: `Ask for approval: ${name}` }).click();
  await dialog(page).getByLabel("Why").fill("Half the price of the others for short texts.");
  await dialog(page).getByRole("button", { name: "Ask" }).click();
  await expect(line).toContainText("waits for approval");
  await expect(custom.getByRole("button", { name: `Change: ${name}` })).toHaveCount(0);

  const second = await makePlatformAdmin(admin);
  await enter(second, `/teams/${PLATFORM.id}/change-requests`);
  const wish = page.getByRole("listitem", { name: `The model ${name} for all teams` });
  await expect(wish).toContainText("http://mock-provider:8900/v1");
  await wish.getByRole("button", { name: "Approve" }).click();
  await dialog(page).getByRole("button", { name: "Approve" }).click();
  await expect(dialog(page)).toBeHidden();

  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/models`);
  await expect(row(page, name)).toContainText("custom");
  const answer = await ask(await makeKey(owner, team), { model: name });
  expect([answer.status, answer.servedBy]).toEqual([200, name]);

  // After the approval, only its price, its quality and its key can be changed.
  await enter(admin, `/teams/${PLATFORM.id}/models`);
  await custom.getByRole("button", { name: `New price: ${name}` }).click();
  await dialog(page).getByLabel("₹ for a million tokens read").fill("9");
  await dialog(page).getByLabel("Where the provider says so").fill("https://models.tomato.example/prices");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(line).toContainText("₹9 and ₹25");
  await expect(line).toContainText("1 older");
  await custom.getByRole("button", { name: `Change: ${name}` }).click();
  await dialog(page).getByLabel("Quality, from 0 to 1").fill("82");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("a number from 0 to 1");
  await dialog(page).getByLabel("Quality, from 0 to 1").fill("0.82");
  await dialog(page).getByLabel("Switched on").uncheck();
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(line).toContainText("switched off");
});

test("a route: made, put in another order, used, chosen for auto and removed", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/routes`);
  await page.getByRole("button", { name: "New route" }).click();
  await dialog(page).getByLabel("Name").fill("support-chat");
  await dialog(page).getByLabel("Model 1", { exact: true }).selectOption("mock-a-ok");
  await dialog(page).getByRole("button", { name: "Add a model" }).click();
  await dialog(page).getByLabel("Model 2", { exact: true }).selectOption("mock-b-ok");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Move model 2 up" }).click();
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "support-chat")).toContainText(/mock-b-ok.*mock-a-ok/);
  expect((await ask(key, { model: "support-chat" })).servedBy).toBe("mock-a-ok"); // the cheaper one, wherever it stands

  await page.getByRole("button", { name: "Change: support-chat" }).click();
  await dialog(page).getByLabel("Who is asked first").selectOption("Shared by weight");
  await dialog(page).getByLabel("Weight of model 1").fill("half");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("a whole number from 0 to 100");
  await dialog(page).getByLabel("Weight of model 1").fill("100");
  await dialog(page).getByLabel("Weight of model 2").fill("0");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "support-chat")).toContainText(/mock-b-ok 100%.*mock-a-ok 0%/);

  await page.getByRole("button", { name: "Use for auto: support-chat" }).click();
  await dialog(page).getByRole("button", { name: "Use it" }).click();
  await expect(row(page, "support-chat")).toContainText("used for “auto”");
  await expect(async () => {
    expect((await ask(key)).servedBy).toBe("mock-b-ok");
  }).toPass({ timeout: 5_000 });

  await page.getByRole("button", { name: "Remove: support-chat" }).click();
  await dialog(page).getByRole("button", { name: "Remove" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("Choose another one first");
  await dialog(page).getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Use for auto: test" }).click();
  await dialog(page).getByRole("button", { name: "Use it" }).click();
  await expect(dialog(page)).toBeHidden();
  await page.getByRole("button", { name: "Remove: support-chat" }).click();
  await dialog(page).getByRole("button", { name: "Remove" }).click();
  await expect(row(page, "support-chat")).toHaveCount(0);
});

test("a route for all teams", async ({ page, admin, enter }) => {
  const name = newName();
  await enter(admin, `/teams/${PLATFORM.id}/routes`);
  const shared = page.getByRole("region", { name: "Routes for all teams", exact: true });
  await shared.getByRole("button", { name: "New route" }).click();
  await dialog(page).getByLabel("Name").fill(name);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(shared.getByRole("row", { name })).toBeVisible();
  // The route of the test teams has models that this form does not know.
  await expect(shared.getByRole("row", { name: "only for teams of tests" }).getByRole("button")).toHaveCount(0);
  await shared.getByRole("button", { name: "Remove: default" }).click();
  await dialog(page).getByRole("button", { name: "Remove" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("it must stay");
  await dialog(page).getByRole("button", { name: "Cancel" }).click();

  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/routes`);
  await expect(row(page, name)).toContainText("for all teams");
  await expect(page.getByRole("button", { name: `Remove: ${name}` })).toHaveCount(0);

  await enter(admin, `/teams/${PLATFORM.id}/routes`);
  await shared.getByRole("button", { name: `Remove: ${name}` }).click();
  await dialog(page).getByRole("button", { name: "Remove" }).click();
  await expect(shared.getByRole("row", { name })).toHaveCount(0);
});

test("a Viewer sees models and routes, and can neither test nor change them", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const viewer = await makePerson(admin.api, "Kabir");
  await join(owner, team, viewer, "Viewer");
  for (const name of ["models", "routes"]) {
    await enter(viewer, `/teams/${team.id}/${name}`);
    await expect(page.getByRole("table")).toContainText("gpt-oss-120b");
    await expect(page.getByRole("main").getByRole("button")).toHaveCount(0);
  }
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`everybody can use the models and the routes, ${colorScheme}`, async ({ page, admin, enter }) => {
    await page.emulateMedia({ colorScheme });
    for (const name of ["models", "routes"]) {
      await enter(admin, `/teams/${PLATFORM.id}/${name}`);
      await expectEverybodyCanUse(page);
    }
    await page.getByRole("button", { name: "Change: default" }).click();
    await expectEverybodyCanUse(page);
  });
}

/** Somebody else who may approve what the first admin has prepared. */
async function makePlatformAdmin(admin: Person): Promise<Person> {
  const person = await makePerson(admin.api, "Meera");
  await join(admin, PLATFORM, person, "Admin");
  return person;
}
