import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, makeToolServer, PLATFORM } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { makeKey, makeOwnKey, useTool } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");
const row = (page: Page, name: string) => page.getByRole("row", { name });
const save = (page: Page, button = "Save") => dialog(page).getByRole("button", { name: button }).click();

/** The pretend shop. It wants this key, which everybody may know. */
const SHOP = "http://mock-provider:8900/mcp-with-key";
const KEY = "invented-tool-key";

test("tools: added by a team, approved by somebody else, tried, and used by a program", async ({
  page,
  admin,
  enter,
}) => {
  const { team, owner } = await makeTeam(admin.api, "Orders");
  await enter(owner, `/teams/${team.id}/tools`);
  await expect(page.getByRole("main")).toContainText("This team has no MCP server of its own");
  await page.getByRole("link", { name: "Add MCP server" }).click();
  await expect(page.getByRole("link", { name: "GitHub" }).first()).toBeVisible(); // a known one
  await expectEverybodyCanUse(page);
  await page.getByRole("link", { name: "Another server" }).click();
  await page.getByLabel("Name", { exact: true }).fill("shop");
  await page.getByLabel("What it is for").fill("Orders of the shop");
  await page.getByLabel("Address").fill(SHOP);
  await expectEverybodyCanUse(page);
  await page.getByRole("button", { name: "Add the server" }).click();

  // Without the key it says why. With it, every tool is there and off.
  await expect(page.getByRole("main").getByRole("note")).toContainText("It refuses our key");
  await page.getByRole("button", { name: "New key" }).click();
  await dialog(page).getByLabel("Key", { exact: true }).fill(KEY);
  await save(page);
  await expect(dialog(page)).toBeHidden();
  await page.getByRole("button", { name: "Look again" }).click();
  await save(page, "Look");
  await expect(row(page, "find_order")).toContainText("reads");
  await expect(row(page, "cancel_order")).toContainText("destroys");
  await expect(row(page, "write_note")).toContainText("unknown");
  await expect(page.locator("body")).not.toContainText(KEY);
  await expectEverybodyCanUse(page);
  const address = page.url();

  await page.getByRole("button", { name: "Change: find_order" }).click();
  await dialog(page).getByLabel("On", { exact: true }).check();
  await dialog(page).getByLabel("Our own words for the model").fill("Use it for every question about an order.");
  await save(page);
  await expect(row(page, "find_order")).toContainText("not approved yet");
  await page.getByRole("button", { name: "Ask for approval" }).click();
  await dialog(page).getByLabel("Why").fill("For the support chat.");
  await save(page, "Ask");
  await expect(page.getByRole("main")).toContainText("Somebody of the Platform team has to decide");

  await enter(admin, `/teams/${PLATFORM.id}/change-requests`);
  const wish = page
    .getByRole("listitem", { name: /The MCP server e2e-.*-shop/ })
    .filter({ hasText: "For the support chat." });
  await expect(wish.first()).toContainText("Use it for every question about an order.");
  await expect(wish.first()).not.toContainText("cancel_order");
  await expectEverybodyCanUse(page);
  await wish.first().getByRole("button", { name: "Approve" }).click();
  await save(page, "Approve");
  await expect(dialog(page)).toBeHidden();

  await enter(owner, address);
  const name = await page.getByRole("heading", { level: 1 }).innerText();
  await page.getByRole("button", { name: "Try: find_order" }).click();
  await dialog(page).getByLabel("Values").fill('{"order_id": "TF-7"}');
  await expect(async () => {
    await save(page, "Call it");
    await expect(dialog(page).getByRole("status")).toContainText("Order TF-7 was delivered", { timeout: 3_000 });
  }).toPass({ timeout: 15_000 });

  const key = await makeKey(owner, team);
  expect(await useTool(key, name, "find_order", { order_id: "TF-8" })).toContain("TF-8 was delivered");
  expect(await useTool(key, name, "cancel_order", { order_id: "TF-8" })).toContain("unknown tool");

  // Another team finds nothing, neither here nor at the gateway.
  const { team: other, owner: stranger } = await makeTeam(admin.api, "Kitchen");
  await enter(stranger, address.replace(team.id, other.id));
  await expect(page.getByRole("heading", { name })).toHaveCount(0);
  expect(await useTool(await makeKey(stranger, other), name, "find_order", { order_id: "TF-8" })).toContain("404");
});

test("a virtual server has the chosen tools, under names of its own", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Orders");
  const server = await makeToolServer(admin.api, owner, team, ["find_order", "write_note"]);
  await enter(owner, `/teams/${team.id}/virtual-servers`);
  await page.getByRole("button", { name: "New virtual MCP server" }).click();
  await dialog(page).getByLabel("Name", { exact: true }).fill("support");
  await dialog(page)
    .getByRole("checkbox", { name: `${server}/find_order` })
    .check();
  await dialog(page).getByLabel(`Name of ${server}/find_order`).fill("look_up");
  await save(page, "Add");
  await expect(row(page, "look_up")).toContainText("reads");
  await expect(row(page, "write_note")).toHaveCount(0);
  await expectEverybodyCanUse(page);
  const name = await page.getByRole("heading", { level: 1 }).innerText();
  const key = await makeKey(owner, team);
  expect(await useTool(key, name, "look_up", { order_id: "TF-9" })).toContain("TF-9 was delivered");
});

test("a Viewer sees the tools and changes nothing", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Orders");
  const server = await makeToolServer(admin.api, owner, team, ["find_order"]);
  const viewer = await makePerson(admin.api, "Kabir");
  await join(owner, team, viewer, "Viewer");
  await enter(viewer, `/teams/${team.id}/tools`);
  await expect(page.getByRole("link", { name: "Add MCP server" })).toHaveCount(0);
  await page.getByRole("link", { name: server }).click();
  await expect(row(page, "find_order")).toBeVisible();
  await expect(page.getByRole("button", { name: /Change|Switch|Remove|Ask/ })).toHaveCount(0);
});

test("an ordinary web service becomes tools", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Orders");
  await enter(owner, `/teams/${team.id}/tools/new?kind=web-service`);
  await page.getByLabel("Name", { exact: true }).fill("search");
  await page.getByLabel("Its OpenAPI document").fill("swagger: '2.0'");
  await page.getByLabel("Address").fill("http://mock-provider:8900");
  await page.getByRole("button", { name: "Add the server" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("no OpenAPI document of version 3");
  await page.getByLabel("Its OpenAPI document").fill(RERANKER);
  await page.getByRole("button", { name: "Add the server" }).click();
  await expect(row(page, "sort_texts")).toContainText("POST /v1/rerank");
  await expect(row(page, "get_health")).toContainText("reads");
  await expectEverybodyCanUse(page);

  await page.getByRole("button", { name: "Change: sort_texts" }).click();
  await dialog(page).getByLabel("On", { exact: true }).check();
  await save(page);
  await page.getByRole("button", { name: "Ask for approval" }).click();
  await dialog(page).getByLabel("Why").fill("To sort search results.");
  await save(page, "Ask");
  const name = await page.getByRole("heading", { level: 1 }).innerText();
  await enter(admin, `/teams/${PLATFORM.id}/change-requests`);
  await page.getByRole("button", { name: `Approve: The MCP server ${name}` }).click();
  await save(page, "Approve");
  await expect(dialog(page)).toBeHidden();
  const body = { model: "any", query: "rice", documents: ["a bus", "rice"] };
  expect(await useTool(await makeKey(owner, team), name, "sort_texts", { body })).toContain("relevance_score");
});

test("at some servers everybody signs in, and works under their own name", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Orders");
  await enter(owner, `/teams/${team.id}/tools/new?kind=another`);
  await page.getByLabel("Name", { exact: true }).fill("mails");
  await page.getByLabel("Address").fill("http://mock-provider:8900/mcp-with-sign-in");
  await page.getByLabel("Under whose name").selectOption("person");
  await page.getByRole("button", { name: "Add the server" }).click();
  await expect(page.getByRole("note")).toContainText("Please sign in first");
  await expectEverybodyCanUse(page);
  const path = new URL(page.url()).pathname;
  await signInAtShop(page, "Asha");
  await expect(row(page, "who_am_i")).toContainText("reads"); // we have looked with her account
  await expect(page.getByRole("region", { name: "Your account there" })).toContainText("You are signed in");
  await expectEverybodyCanUse(page);

  await page.getByRole("button", { name: "Change: who_am_i" }).click();
  await dialog(page).getByLabel("On", { exact: true }).check();
  await save(page);
  await page.getByRole("button", { name: "Ask for approval" }).click();
  await dialog(page).getByLabel("Why").fill("To read our mails.");
  await save(page, "Ask");
  const name = await page.getByRole("heading", { level: 1 }).innerText();
  await enter(admin, `/teams/${PLATFORM.id}/change-requests`);
  await page.getByRole("button", { name: `Approve: The MCP server ${name}` }).click();
  await save(page, "Approve");
  await expect(dialog(page)).toBeHidden();

  const ravi = await makePerson(admin.api, "Ravi");
  await join(owner, team, ravi, "Developer");
  const [hers, his] = [await makeOwnKey(owner, team), await makeOwnKey(ravi, team)];
  expect(await useTool(hers, name, "who_am_i", {})).toContain("You are Asha.");
  expect(await useTool(await makeKey(owner, team), name, "who_am_i", {})).toContain("no person is asking here");
  expect(await useTool(his, name, "who_am_i", {})).toContain("You are not signed in");
  await enter(ravi, path);
  await signInAtShop(page, "Ravi");
  expect(await useTool(his, name, "who_am_i", {})).toContain("You are Ravi.");
  expect(await useTool(hers, name, "who_am_i", {})).toContain("You are Asha.");
});

async function signInAtShop(page: Page, name: string) {
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByLabel("Your name").fill(name); // on the page of the pretend shop
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("region", { name: "Your account there" })).toContainText("You are signed in");
}

const RERANKER = `
openapi: 3.1.0
paths:
  /health: { get: { summary: Says that it is running } }
  /v1/rerank:
    post:
      operationId: sort_texts
      summary: Sorts texts by how well they answer a question
      requestBody: { required: true, content: { application/json: { schema: { type: object } } } }
`;
