import type { Page } from "@playwright/test";

import { makeTeam, PLATFORM } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider, waitForTrace } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");
const row = (page: Page, name: string) => page.getByRole("row", { name });

/** With PICTURES=folder, a picture of each page, for whoever wants to look at them. */
async function keepPicture(page: Page, name: string): Promise<void> {
  if (process.env.PICTURES) await page.screenshot({ path: `${process.env.PICTURES}/${name}.png`, fullPage: true });
}

test("numbers of a team, and an opinion about an answer", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/overview`);
  await expect(page.getByRole("region", { name: "First steps" })).toContainText("Ask the first question");
  await keepPicture(page, "first-steps");

  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  const { id } = await ask(key, {});
  await waitForTrace(owner, team, id);
  await page.goto(`/teams/${team.id}/traces/${id}`);
  await page.getByRole("button", { name: "It was not good" }).click();
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("region", { name: "Was the answer good?" })).toContainText("0 good, 1 not good");
  await keepPicture(page, "opinion");
  await expectEverybodyCanUse(page);

  await page.goto(`/teams/${team.id}/numbers`);
  await page.getByRole("link", { name: "Applications", exact: true }).last().click();
  await expect(row(page, "refund-agent")).toContainText("1");
  await keepPicture(page, "numbers");
  await expectEverybodyCanUse(page);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download" }).first().click();
  expect((await download).suggestedFilename()).toMatch(/\.csv$/);

  await page.goto(`/teams/${team.id}/unused-access`);
  await keepPicture(page, "unused-access");
  await expectEverybodyCanUse(page);
});

test("what is kept", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/kept`);
  await page.getByRole("button", { name: "Change: refund-agent" }).click();
  await dialog(page).getByLabel("Keep the text").uncheck();
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "refund-agent")).toContainText("not kept");
  await keepPicture(page, "kept");
  await expectEverybodyCanUse(page);

  await expect(async () => {
    const { id } = await ask(key, { question: "A sentence that nobody keeps" });
    await waitForTrace(owner, team, id);
    await page.goto(`/teams/${team.id}/traces/${id}`);
    await expect(page.getByRole("main")).not.toContainText("A sentence that nobody keeps", { timeout: 500 });
  }).toPass({ timeout: 20_000 });
});

test("a key that works only from some networks, and is renewed", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/keys`);
  await page.getByRole("button", { name: /^Renew/ }).click();
  await dialog(page).getByRole("button", { name: "Renew", exact: true }).click();
  const secret = await dialog(page).getByTestId("secret").innerText();
  expect(secret).not.toBe(key);
  await dialog(page).getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("main")).toContainText("a new one is there");
  for (const one of [key, secret]) {
    await expect(async () => expect((await ask(one, {})).status).toBe(200)).toPass({ timeout: 10_000 });
  }

  await page.getByRole("button", { name: "Networks: refund-agent" }).click();
  await dialog(page).getByLabel("Networks").fill("203.0.113.0/24");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "refund-agent").first()).toContainText("203.0.113.0/24");
  await expect(async () => expect((await ask(secret, {})).status).toBe(403)).toPass({ timeout: 10_000 });
  await keepPicture(page, "keys");
  await expectEverybodyCanUse(page);
});

test("the settings of a team as a file", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/settings-file`);
  const text = page.getByLabel("Settings", { exact: true });
  await expect(page.getByRole("button", { name: "Apply these changes" })).toBeDisabled();
  await text.fill("{ limits: }");
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("This is not JSON");

  const limit = { name: "Few questions", for_each: "person", period: "day", limit_requests: 5 };
  const policy = { name: "Basil", group: "nowhere", places: ["question"] };
  await text.fill(JSON.stringify({ limits: [limit], policies: [policy] }));
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByRole("list", { name: "Problems" })).toContainText('"nowhere"');
  await expect(page.getByRole("button", { name: "Apply these changes" })).toBeDisabled();

  await text.fill(JSON.stringify({ limits: [limit] }, null, 2));
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByRole("list", { name: "What would change" })).toContainText("Few questions");
  await keepPicture(page, "settings-file");
  await expectEverybodyCanUse(page);
  await page.getByRole("button", { name: "Apply these changes" }).click();
  await expect(page.getByRole("list", { name: "Applied. This has changed" })).toContainText("Few questions");
  await page.goto(`/teams/${team.id}/budgets`);
  await expect(row(page, "Few questions")).toContainText("5 requests a day, each person");
});

test("how the platform is", async ({ page, admin, enter }) => {
  await enter(admin, `/teams/${PLATFORM.id}/health`);
  await expect(row(page, "Gateway 1")).toContainText("ready");
  await expect(row(page, "Agents and knowledge")).toContainText("ready");
  await keepPicture(page, "health");
  await expectEverybodyCanUse(page);
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/health`);
  await expect(page.getByRole("main")).not.toContainText("Gateway 1");
});
