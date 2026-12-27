import type { Page } from "@playwright/test";

import { makeTeam, must, PLATFORM, TEST_SLUG } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");
const row = (page: Page, name: string) => page.getByRole("row", { name });

test("a limit stops an application, and the team is told", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/budgets`);

  await page.getByRole("button", { name: "New limit" }).click();
  await dialog(page).getByLabel("Name").fill("Few questions");
  await dialog(page).getByLabel("Who has it").selectOption("Each application");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("Write an amount");
  await dialog(page).getByLabel("Requests", { exact: true }).fill("2");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "Few questions")).toContainText("2 requests a day, each application");

  await expect(async () => {
    const { status, text } = await ask(key, {});
    expect([status, text.includes("Few questions")]).toEqual([429, true]);
  }).toPass({ timeout: 10_000 });
  await expect(async () => {
    await page.reload();
    // Or 3 of 2: a gateway knows a new limit within a second, and a question that came before that counts too.
    await expect(row(page, "Few questions").first()).toContainText(/[2-9] of 2 requests/, { timeout: 500 });
    await expect(page.getByRole("region", { name: "Alerts", exact: true })).toContainText("100%", { timeout: 500 });
  }).toPass({ timeout: 15_000 });
  await expectEverybodyCanUse(page);
});

test("a provider account with nothing left: its key is not used, and another provider answers", async ({
  page,
  admin,
  enter,
}) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  const first = (await ask(key)).servedBy!; // of the two pretend providers
  const account = first.replace(/-ok$/, "");

  await enter(owner, `/teams/${team.id}/budgets`);
  await page.getByRole("button", { name: "New limit" }).click();
  await dialog(page).getByLabel("Name").fill("Few for one account");
  await dialog(page).getByLabel("Who has it").selectOption("Each provider account");
  await dialog(page).getByLabel("Requests", { exact: true }).fill("5");
  await dialog(page).getByLabel("Only for these requests").fill("provider = no-such-account");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText('no provider account called "no-such-account"');
  await dialog(page).getByLabel("Only for these requests").fill(`provider = ${account}`);
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "Few for one account")).toContainText(`5 requests a day, each provider account`);
  await page.waitForTimeout(2000); // a gateway knows a new limit within a second

  // All at once, through both gateways: exactly five reach the account, and nobody goes without an answer.
  const answers = await Promise.all(
    Array.from({ length: 30 }, (_, place) => ask(key, { question: `Where is order ${place}?` })),
  );
  expect(answers.filter(({ status }) => status !== 200)).toEqual([]);
  expect(answers.filter(({ servedBy }) => servedBy === first)).toHaveLength(5);

  await expect(async () => {
    await page.reload();
    await expect(row(page, "Few for one account").first()).toContainText("5 of 5 requests", { timeout: 500 });
  }).toPass({ timeout: 15_000 });

  // With nothing left at the other one either, the caller is told why.
  const other = answers.find(({ servedBy }) => servedBy !== first)!.servedBy!.replace(/-ok$/, "");
  await page.getByRole("button", { name: "New limit" }).click();
  await dialog(page).getByLabel("Name").fill("Nothing for the other");
  await dialog(page).getByLabel("Who has it").selectOption("Each provider account");
  await dialog(page).getByLabel("Requests", { exact: true }).fill("0");
  await dialog(page).getByLabel("Only for these requests").fill(`provider = ${other}`);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(async () => {
    const { status, text } = await ask(key, {});
    expect([status, text.includes("for each provider account")]).toEqual([429, true]);
  }).toPass({ timeout: 10_000 });
});

test("a limit of the company for each person", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const name = `${TEST_SLUG}${Math.random().toString(36).slice(2, 10)}`;
  const body = {
    name,
    covers: "chosen" as const,
    chosen_teams: [team.id],
    for_each: "person" as const,
    period: "week" as const,
    limit_micro_inr: 200_000_000,
    only_warns: false,
    only_for: [],
    exceptions: [],
  };
  must(await admin.api.POST("/api/teams/{team_id}/limits", { params: { path: { team_id: PLATFORM.id } }, body }));
  await enter(owner, `/teams/${team.id}/budgets`);
  const limits = page.getByRole("region", { name: "Limits of the company" });
  await expect(limits.getByRole("row", { name })).toContainText("₹200.00 a week, each person");
  await expect(limits.getByRole("button")).toHaveCount(0);
  await enter(owner, `/teams/${team.id}/access`);
  await expect(row(page, name)).toContainText("₹0 of ₹200.00");
  await expectEverybodyCanUse(page);
});
