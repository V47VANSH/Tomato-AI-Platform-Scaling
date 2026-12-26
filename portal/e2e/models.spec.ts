import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, PLATFORM, TEST_SLUG } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider, waitForTrace } from "./traffic";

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

  // Each kind of model is asked something that it can answer.
  for (const model of ["mock-a-embedding", "mock-a-rerank", "mock-a-moderation"]) {
    await page.getByRole("button", { name: `Test: ${model}` }).click();
    await expect(row(page, model).getByRole("status")).toContainText("It answered in");
  }

  // The gateway would hide this failure from a caller. Whoever tests the model has to see it.
  await page.getByRole("button", { name: "Test: mock-a-error-500" }).click();
  await expect(row(page, "mock-a-error-500").getByRole("status")).toHaveText(
    "It did not answer: answered with an error (500). mock-a-ok answered in its place.",
    { timeout: 15_000 },
  );
});

test("a route: made, put in another order, used, chosen for auto and removed", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/routes`);
  await page.getByRole("button", { name: "New virtual model" }).click();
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

test("a route with rules: only some requests get the first model, and with other settings", async ({
  page,
  admin,
  enter,
}) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/routes`);
  await page.getByRole("button", { name: "New virtual model" }).click();
  await dialog(page).getByLabel("Name").fill("by-region");
  await dialog(page).getByLabel("Who is asked first").selectOption("In this order");
  await dialog(page).getByLabel("Model 1", { exact: true }).selectOption("mock-b-ok");
  await dialog(page).getByRole("button", { name: "Add a model" }).click();
  await dialog(page).getByLabel("Model 2", { exact: true }).selectOption("mock-a-ok");
  await dialog(page).getByText("Rules for mock-b-ok").click();
  await dialog(page).getByLabel("Only for these requests").first().fill("region is south");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("Write each condition like");
  await dialog(page).getByLabel("Only for these requests").first().fill("region = south, west");
  await dialog(page).getByLabel("Tries").first().fill("1");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "by-region")).toContainText("only for region = south, west; 1 try");
  await expect(async () => {
    expect((await ask(key, { model: "by-region", headers: { "X-Tomato-Labels": "region=west" } })).servedBy).toBe(
      "mock-b-ok",
    );
  }).toPass({ timeout: 5_000 });
  expect((await ask(key, { model: "by-region", headers: { "X-Tomato-Labels": "region=north" } })).servedBy).toBe(
    "mock-a-ok",
  );

  await page.getByRole("button", { name: "Change: by-region" }).click();
  await expect(dialog(page).getByLabel("Only for these requests").first()).toHaveValue("region = south, west");
});

test("two models share the requests of a route, a third gets copies, and the report compares them", async ({
  page,
  admin,
  enter,
}) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/routes`);
  await page.getByRole("button", { name: "New virtual model" }).click();
  await dialog(page).getByLabel("Name").fill("shared");
  await dialog(page).getByLabel("Who is asked first").selectOption("Shared by weight");
  await dialog(page).getByLabel("Model 1", { exact: true }).selectOption("mock-b-ok");
  await dialog(page).getByRole("button", { name: "Add a model" }).click();
  await dialog(page).getByLabel("Model 2", { exact: true }).selectOption("mock-a-ok");
  await dialog(page).getByLabel("Weight of model 2").fill("0");
  const copies = dialog(page).getByLabel("Try another model with copies");
  await expect(copies.getByRole("option", { name: "mock-b-ok" })).toHaveCount(0); // it is in the route
  await copies.selectOption("mock-a-error-500");
  await dialog(page).getByLabel("Of 100 requests, copy").fill("all");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("Copies are for 1 to 100");
  await dialog(page).getByLabel("Of 100 requests, copy").fill("100");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "shared")).toContainText("100% are copied to mock-a-error-500");

  await expect(async () => {
    const { servedBy, id } = await ask(key, { model: "shared" });
    expect(servedBy).toBe("mock-b-ok"); // the default route, which answers until the new one is known, has another
    await waitForTrace(owner, team, id);
  }).toPass({ timeout: 20_000 });

  await page.getByRole("link", { name: "How its models do: shared" }).click();
  await expect(page.getByRole("heading", { name: "Models of shared" })).toBeVisible();
  const table = (name: string) => page.getByRole("region", { name: `Table: ${name}` });
  await expect(async () => {
    await page.reload();
    await expect(table("The same questions, answered twice")).toContainText("got the copies", { timeout: 1_000 });
  }).toPass({ timeout: 20_000 });
  await expect(
    table("Requests by the model that was asked first").getByRole("row", { name: "mock-b-ok" }),
  ).toContainText("100%");
  await expect(table("Requests by the model that was asked first").getByRole("row", { name: "error-500" })).toHaveCount(
    0,
  );
  await expectEverybodyCanUse(page);
  await table("The newest questions with a copy").getByRole("link", { name: "mock-a-error-500" }).first().click();
  await expect(page).toHaveURL(/traces/);

  await enter(owner, `/teams/${team.id}/traces`);
  await expect(page.getByRole("table")).toContainText("mock-b-ok");
  await expect(page.getByRole("table")).not.toContainText("mock-a-error-500"); // a copy is a request of nobody
});

test("a route for all teams", async ({ page, admin, enter }) => {
  const name = newName();
  await enter(admin, `/teams/${PLATFORM.id}/routes`);
  const shared = page.getByRole("region", { name: "Virtual models for all teams", exact: true });
  await shared.getByRole("button", { name: "New virtual model" }).click();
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

test("the page says which model would answer, and why the others would not", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  await enter(owner, `/teams/${team.id}/routes`);
  const card = page.getByRole("region", { name: "Which model would answer now?" });
  await expect(async () => {
    // The gateways know a new team within two seconds.
    await card.getByRole("button", { name: "Explain" }).click();
    await expect(card.getByRole("status")).toContainText("would answer", { timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
  await expect(card.getByRole("list", { name: "Asked in this order" }).getByRole("listitem").first()).toContainText(
    "answers",
  );

  await card.getByLabel("Its data").selectOption("restricted");
  await card.getByRole("button", { name: "Explain" }).click();
  await expect(card.getByRole("status")).toContainText("It would be refused");
  await expect(card.getByRole("list", { name: "Left out" })).toContainText("may not get data that is this sensitive");
  await expectEverybodyCanUse(page);

  await card.getByLabel("Labels").fill("south");
  await card.getByRole("button", { name: "Explain" }).click();
  await expect(card.getByRole("alert")).toContainText("region=south");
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
