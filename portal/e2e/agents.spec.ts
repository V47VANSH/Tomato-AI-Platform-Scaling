import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, makeToolServer } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { useThePretendProvider } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");

test("an agent is made in the console, tried, made live, and waits for a person", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Orders");
  useThePretendProvider(team);
  const server = await makeToolServer(admin.api, owner, team, ["find_order"]);
  const asha = await makePerson(admin.api, "Asha");
  await join(owner, team, asha, "Developer");

  await enter(owner, `/teams/${team.id}/skills`);
  await page.getByRole("button", { name: "New skill" }).click();
  await dialog(page).getByLabel("Name").fill("say-sorry");
  await dialog(page).getByLabel("When an agent needs it").fill("When somebody complains");
  await dialog(page).getByLabel("The whole text").fill("Say sorry once, and then help.");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Add" }).click();
  await expect(page.getByText("When somebody complains")).toBeVisible();
  await expectEverybodyCanUse(page);

  await page.goto(`/teams/${team.id}/agents`);
  await page.getByRole("button", { name: "New agent" }).click();
  await dialog(page).getByLabel("Name", { exact: true }).fill("orders");
  await dialog(page).getByLabel("What people call it").fill("Order helper");
  await dialog(page).getByLabel("Its role").selectOption("Developer");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Go on" }).click();

  await page.getByLabel("Instructions").fill("Look at the order, and say how it is.");
  await page.getByLabel("Model or virtual model").selectOption("mock-a-tool-call");
  await page.getByLabel(`${server}/find_order`).check();
  await page.getByLabel(/say-sorry$/).check();
  await expectEverybodyCanUse(page);
  await page.getByRole("button", { name: "Save and try" }).click();
  await page.getByLabel("Your question").fill("Where is TF-7?");
  await expectEverybodyCanUse(page);
  await page.getByRole("button", { name: "Ask" }).click();
  await expect(page.getByText("3 steps")).toBeVisible({ timeout: 15_000 });
  await page.getByText("3 steps").click();
  await expect(page.getByText("Used the tool")).toBeVisible();
  await expectEverybodyCanUse(page);

  await page.getByRole("link", { name: "About this agent" }).click();
  await page.getByRole("button", { name: "Make live: version 1" }).click();
  await dialog(page).getByRole("button", { name: "Make live" }).click();
  await expect(page.getByRole("row", { name: /^1 live/ })).toBeVisible();
  await page.getByRole("button", { name: "Add a time" }).click();
  await dialog(page).getByLabel("Name").fill("Every morning");
  await dialog(page).getByLabel("What it is asked").fill("What is new?");
  await dialog(page).getByRole("button", { name: "Add" }).click();
  await expect(page.getByRole("row", { name: "Every morning" })).toContainText("Monday to Friday at 08:00");
  await expectEverybodyCanUse(page);
  const here = new URL(page.url()).pathname;
  await page.goto(`/teams/${team.id}/agents`);
  await expect(page.getByRole("region", { name: "Who calls what", exact: true })).toContainText("find_order");
  await expectEverybodyCanUse(page);

  // From now on somebody has to allow each call.
  const rule = { name: "Everything", covers: "own" as const, chosen_teams: [], outcome: "ask" as const };
  const nothing = { tools: [], effects: [], arguments: [], only_for: [], exceptions: [] };
  const params = { path: { team_id: team.id } };
  await owner.api.POST("/api/teams/{team_id}/tool-rules", { params, body: { ...rule, ...nothing } });
  await enter(asha, `${here}/talk`);
  await page.getByLabel("Your question").fill("And where is TF-8?");
  await page.waitForTimeout(1500); // the gateways learn about the rule within a second
  await page.getByRole("button", { name: "Ask" }).click();
  await expect(page.getByText("It waits until somebody allows this call")).toBeVisible({ timeout: 15_000 });
  await expectEverybodyCanUse(page);
  const conversation = new URL(page.url()).pathname;

  await enter(owner, `/teams/${team.id}/approvals`);
  const call = page.getByRole("listitem", { name: `${server}/find_order` });
  await expect(call).toContainText("Asha");
  await call.getByRole("button", { name: "Approve" }).click();
  await dialog(page).getByRole("button", { name: "Approve" }).click();
  await enter(asha, conversation);
  await expect(page.getByText("3 steps")).toBeVisible({ timeout: 15_000 });

  // Switched off, it answers nobody.
  await enter(owner, here);
  await page.getByRole("button", { name: "Switch off" }).click();
  await dialog(page).getByRole("button", { name: "Switch off" }).click();
  await expect(dialog(page)).toBeHidden(); // while it closes, its own button is called "Switch on" too
  await expect(page.getByRole("button", { name: "Switch on" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Ask it" })).toHaveCount(0);
});
