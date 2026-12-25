import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, makeToolServer } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { makeKey, makeOwnKey, useTool } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");

test("a call waits for a person, who decides about exactly these values", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Orders");
  const server = await makeToolServer(admin.api, owner, team, ["find_order"]);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/approvals`);
  await page.getByRole("button", { name: "New rule" }).click();
  await dialog(page).getByLabel("Name").fill("Old orders");
  await dialog(page).getByLabel("Tools", { exact: true }).fill(`${server}/*`);
  await dialog(page).getByLabel("Only with these values").fill("order_id == 7");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("Write each one like");
  await dialog(page).getByLabel("Only with these values").fill("order_id = TF-7");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("row", { name: "Old orders" })).toContainText("if order_id = TF-7");

  const find = (order_id: string) => useTool(key, server, "find_order", { order_id });
  await expect(async () => expect(await find("TF-7")).toContain("waits for the approval")).toPass({ timeout: 10_000 });
  expect(await find("TF-1")).toContain("TF-1 was delivered");
  await page.reload();
  const call = page.getByRole("listitem", { name: `${server}/find_order` });
  await expect(call).toContainText("because of the rule Old orders");
  await expect(call).toContainText("TF-7");
  await expectEverybodyCanUse(page);
  await call.getByRole("button", { name: "Approve" }).click();
  await dialog(page).getByRole("button", { name: "Approve" }).click();
  await expect(call).toContainText("approved, not used yet");
  expect(await find("TF-7")).toContain("TF-7 was delivered");
  expect(await find("TF-7")).toContain("waits for the approval"); // the approval counted once
  await page.reload();
  await call.getByRole("button", { name: "Refuse" }).click();
  await dialog(page).getByLabel("Why").fill("One look is enough.");
  await dialog(page).getByRole("button", { name: "Refuse" }).click();
  await expect(call.filter({ hasText: "Refused by" })).toContainText("One look is enough.");
  expect(await find("TF-7")).toContain("One look is enough.");
});

test("nobody decides about their own call", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Orders");
  const server = await makeToolServer(admin.api, owner, team, ["find_order"]);
  await owner.api.POST("/api/teams/{team_id}/tool-rules", {
    params: { path: { team_id: team.id } },
    body: {
      name: "Everything",
      covers: "own",
      chosen_teams: [],
      outcome: "ask",
      tools: [],
      effects: [],
      arguments: [],
      only_for: [],
      exceptions: [],
    },
  });
  const key = await makeOwnKey(owner, team);
  await expect(async () => {
    expect(await useTool(key, server, "find_order", { order_id: "TF-1" })).toContain("waits for the approval");
  }).toPass({ timeout: 10_000 });
  await enter(owner, `/teams/${team.id}/approvals`);
  const call = page.getByRole("listitem", { name: `${server}/find_order` });
  await expect(call).toContainText("Somebody else decides");
  await expect(call.getByRole("button", { name: "Approve" })).toHaveCount(0);

  const dev = await makePerson(admin.api, "Dev");
  await join(owner, team, dev, "Developer");
  await enter(dev, `/teams/${team.id}/approvals`);
  await expect(page.getByText("No call waits")).toBeVisible(); // a Developer sees only their own
});
