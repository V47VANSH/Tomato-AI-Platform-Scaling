import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, type Person, PLATFORM, TEST_SLUG } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, callService, makeKey } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");
const row = (page: Page, name: string) => page.getByRole("row", { name });
const newName = () => TEST_SLUG + Math.random().toString(36).slice(2, 10);
const save = (page: Page, button = "Save") => dialog(page).getByRole("button", { name: button }).click();

/** The pretend provider answers to this name, and it is not on the list of known ones. */
const SERVER = "http://mock-provider:8900/v1";

test("an account of the Platform team: added, tried, approved by somebody else, and used by a team", async ({
  page,
  admin,
  enter,
}) => {
  const name = newName();
  const model = `${name}/quick`;
  await enter(admin, `/teams/${PLATFORM.id}/providers`);
  await page.getByRole("link", { name: "New account" }).click();
  await page.getByRole("link", { name: "Another server" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Address").fill("http://169.254.169.254/latest");
  await page.getByLabel("Key", { exact: true }).fill("a-key-nobody-may-see");
  await page.getByLabel("More headers").fill("X-Team: a-header-nobody-may-see");
  await page.getByRole("button", { name: "Add the account" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toBeVisible(); // the address where a cloud keeps its secrets
  await page.getByLabel("Address").fill(SERVER);
  await page.getByRole("button", { name: "Add the account" }).click();

  await expect(page.getByRole("heading", { name })).toBeVisible(); // its own page
  await expect(page.getByRole("main")).toContainText("X-Team");
  await expect(page.locator("body")).not.toContainText("nobody-may-see");
  await page.getByRole("button", { name: "Describe a model" }).click();
  await dialog(page).getByLabel("Name", { exact: true }).fill("quick");
  await dialog(page).getByLabel("Its name on that server").fill("mock-ok");
  await dialog(page).getByLabel("Longest input, in tokens").fill("131,072");
  await dialog(page).getByLabel("₹ for a million tokens read").fill("8.50");
  await dialog(page).getByLabel("₹ for a million written").fill("25");
  await dialog(page).getByLabel("₹ for a million read again").fill("0.85");
  await dialog(page).getByLabel("It can use tools").check();
  await save(page, "Add");
  await expect(row(page, model)).toContainText("₹8.5 and ₹25");
  await expect(row(page, model)).toContainText("₹0.85 read again");

  await page.goto(`/teams/${PLATFORM.id}/models`);
  await expect(async () => {
    await page.getByRole("button", { name: `Test: ${model}` }).click(); // the gateways know it within a second
    await expect(row(page, model).getByRole("status")).toContainText("It answered in", { timeout: 3_000 });
  }).toPass({ timeout: 15_000 });

  await page.goto(`/teams/${PLATFORM.id}/providers`);
  await page.getByRole("link", { name }).click();
  await page.getByRole("button", { name: "Ask for approval" }).click();
  await dialog(page).getByLabel("Why").fill("Half the price of the others for short texts.");
  await save(page, "Ask");
  await expect(page.getByRole("main")).toContainText("Somebody of the Platform team has to decide");
  await expect(page.getByRole("button", { name: "Describe a model" })).toHaveCount(0);

  const second = await makePlatformAdmin(admin);
  await enter(second, `/teams/${PLATFORM.id}/change-requests`);
  const wish = page.getByRole("listitem", { name: `The provider account ${name}` });
  await expect(wish).toContainText(SERVER);
  await expect(wish.getByRole("row", { name: model })).toContainText("₹8.5 and ₹25");
  await expect(wish.getByRole("row", { name: model })).toContainText("₹0.85 read again");
  await wish.getByRole("button", { name: "Approve" }).click();
  await save(page, "Approve");
  await expect(dialog(page)).toBeHidden();

  // It belongs to the Platform team, so it is for everybody.
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/models`);
  await expect(row(page, model)).toContainText("tools");
  const answer = await ask(await makeKey(owner, team), { model });
  expect([answer.status, answer.servedBy]).toEqual([200, model]);

  // A limit for the whole account counts for every team.
  await enter(admin, `/teams/${PLATFORM.id}/providers`);
  await page.getByRole("link", { name }).click();
  const limits = page.getByRole("region", { name: "Limits of this account", exact: true });
  await limits.getByRole("button", { name: "New limit" }).click();
  await dialog(page).getByLabel("Requests", { exact: true }).fill("1");
  await expectEverybodyCanUse(page);
  await save(page);
  await expect(limits.getByRole("row", { name: `${name}, each day` })).toContainText("1 requests a day");
  const key = await makeKey(owner, team, "second-program");
  await expect(async () => {
    const { status, servedBy, text } = await ask(key, { model });
    expect(servedBy === model ? "still answers" : `${status} ${text}`).not.toBe("still answers");
  }).toPass({ timeout: 10_000 });
  await enter(owner, `/teams/${team.id}/budgets`);
  await expect(page.getByRole("region", { name: "Limits of the company", exact: true })).toContainText(
    `${name}, each day`,
  );

  // What was approved stays. Its price, its quality and its key can still be changed.
  await enter(admin, `/teams/${PLATFORM.id}/providers`);
  await page.getByRole("link", { name }).click();
  await page.getByRole("button", { name: `New price: ${model}` }).click();
  await dialog(page).getByLabel("₹ for a million tokens read").fill("9");
  await dialog(page).getByLabel("Where the provider says so").fill("https://models.tomato.example/prices");
  await save(page);
  await expect(row(page, model)).toContainText("₹9 and ₹25");
  await expect(row(page, model)).toContainText("1 older");
  await page.getByRole("button", { name: `Change: ${model}` }).click();
  await dialog(page).getByLabel("Quality, from 0 to 1").fill("82");
  await save(page);
  await expect(dialog(page).getByRole("alert")).toContainText("a number from 0 to 1");
  await dialog(page).getByLabel("Quality, from 0 to 1").fill("0.82");
  await dialog(page).getByLabel("Switched on").uncheck();
  await save(page);
  await expect(row(page, model)).toContainText("switched off");
  await page.getByRole("button", { name: "Take back approval" }).click();
  await save(page, "Take it back");
  await expect(page.getByRole("main")).toContainText("not approved yet");
});

test("a team adds an account at a known provider, and another team does not see it", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/providers/new?provider=openai`);
  await expect(page.getByLabel("Address")).toHaveValue("https://api.openai.com/v1");
  await expectEverybodyCanUse(page);
  await page.getByLabel("Key", { exact: true }).fill("invented");
  await page.getByLabel("gpt-6-luna").check();
  await page.getByRole("button", { name: "Add the account" }).click();
  await expect(page.getByRole("row", { name: /-openai\/gpt-6-luna/ })).toContainText("not approved yet");
  await expect(page.getByRole("main")).toContainText("Nobody can use it before somebody of the Platform team");
  await expectEverybodyCanUse(page);
  const address = page.url();

  await page.getByRole("button", { name: "Add known models" }).click();
  await expect(dialog(page).getByLabel("gpt-6-luna")).toHaveCount(0); // it is there already
  await dialog(page).getByLabel("text-embedding-3-small").check();
  await save(page, "Add");
  await expect(page.getByRole("row", { name: /text-embedding-3-small/ })).toContainText("embeddings");

  const { team: other, owner: stranger } = await makeTeam(admin.api, "Kitchen");
  await enter(stranger, `/teams/${other.id}/providers`);
  await expect(page.getByRole("main")).toContainText("This team has no account of its own");
  await page.goto(address.replace(team.id, other.id));
  await expect(page.getByRole("heading", { name: /-openai/ })).toHaveCount(0);

  await enter(admin, `/teams/${PLATFORM.id}/providers`);
  const others = page.getByRole("region", { name: "Accounts of other teams", exact: true });
  await expect(others.getByRole("row", { name: "OpenAI" }).first()).toContainText("not approved yet");
});

test("a call of a web service: described, approved, and used by a team with its own key", async ({
  page,
  admin,
  enter,
}) => {
  const name = newName();
  const call = `${name}/rank`;
  await enter(admin, `/teams/${PLATFORM.id}/providers/new?provider=web-service`);
  await expectEverybodyCanUse(page);
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Address").fill(SERVER);
  await page.getByRole("button", { name: "Add the account" }).click();
  await page.getByRole("button", { name: "Add a call" }).click();
  await dialog(page).getByLabel("Name", { exact: true }).fill("rank");
  await dialog(page).getByLabel("Path").fill("/rerank");
  await dialog(page).getByLabel("₹ for one call").fill("0.25");
  await expectEverybodyCanUse(page);
  await save(page, "Add");
  await expect(row(page, call)).toContainText("POST /rerank");
  await expect(row(page, call)).toContainText("₹0.25 a call");
  await page.getByRole("button", { name: "Ask for approval" }).click();
  await dialog(page).getByLabel("Why").fill("To sort search results.");
  await save(page, "Ask");
  await expect(page.getByRole("main")).toContainText("Somebody of the Platform team has to decide");

  await enter(await makePlatformAdmin(admin), `/teams/${PLATFORM.id}/change-requests`);
  const wish = page.getByRole("listitem", { name: `The provider account ${name}` });
  await expect(wish.getByRole("row", { name: call })).toContainText("₹0.25 a call");
  await wish.getByRole("button", { name: "Approve" }).click();
  await save(page, "Approve");
  await expect(dialog(page)).toBeHidden();

  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/models`);
  const services = page.getByRole("region", { name: "Web services", exact: true });
  await expect(services.getByRole("row", { name: call })).toContainText(`/v1/services/${call}`);
  await expectEverybodyCanUse(page);
  const reply = await callService(await makeKey(owner, team), call, { query: "rice", documents: ["rice", "a bus"] });
  expect(reply.results[0].index).toBe(0);
});

test("a Viewer sees the accounts and changes nothing", async ({ page, admin, enter }) => {
  const viewer = await makePerson(admin.api, "Kabir");
  await join(admin, PLATFORM, viewer, "Viewer");
  await enter(viewer, `/teams/${PLATFORM.id}/providers`);
  await page.getByRole("link", { name: "groq", exact: true }).click();
  await expect(page.getByRole("row", { name: "gpt-oss-120b" }).first()).toBeVisible();
  await expect(page.getByRole("main").getByRole("button")).toHaveCount(0);
  await page.goto(`/teams/${PLATFORM.id}/providers/new`);
  await expect(page.getByRole("main")).toContainText("Your role does not include this page");
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`everybody can use the provider accounts, ${colorScheme}`, async ({ page, admin, enter }) => {
    await page.emulateMedia({ colorScheme });
    await enter(admin, `/teams/${PLATFORM.id}/providers`);
    await expectEverybodyCanUse(page);
    await page.goto(`/teams/${PLATFORM.id}/providers/new`);
    await expectEverybodyCanUse(page);
    await page.goto(`/teams/${PLATFORM.id}/providers`);
    await page.getByRole("link", { name: "groq", exact: true }).click();
    await page.getByRole("button", { name: "New key" }).click();
    await expectEverybodyCanUse(page);
  });
}

/** Somebody else who may approve what the first admin has prepared. */
async function makePlatformAdmin(admin: Person): Promise<Person> {
  const person = await makePerson(admin.api, "Meera");
  await join(admin, PLATFORM, person, "Admin");
  return person;
}
