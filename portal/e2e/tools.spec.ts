import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, makeToolServer, PLATFORM } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { makeKey, useTool } from "./traffic";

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
  await expect(page.getByRole("main")).toContainText("This team has no tool server of its own");
  await page.getByRole("button", { name: "New tool server" }).click();
  await dialog(page).getByLabel("Name", { exact: true }).fill("shop");
  await dialog(page).getByLabel("What it is for").fill("Orders of the shop");
  await dialog(page).getByLabel("Address").fill(SHOP);
  await expectEverybodyCanUse(page);
  await save(page, "Add");

  // Without the key it says why. With it, every tool is there and off.
  await expect(page.getByRole("main").getByRole("alert")).toContainText("It refuses our key");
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
    .getByRole("listitem", { name: /The tool server e2e-.*-shop/ })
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
  await enter(owner, `/teams/${team.id}/tools`);
  await page.getByRole("button", { name: "New virtual server" }).click();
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
  await expect(page.getByRole("button", { name: "New tool server" })).toHaveCount(0);
  await page.getByRole("link", { name: server }).click();
  await expect(row(page, "find_order")).toBeVisible();
  await expect(page.getByRole("button", { name: /Change|Switch|Remove|Ask/ })).toHaveCount(0);
});
