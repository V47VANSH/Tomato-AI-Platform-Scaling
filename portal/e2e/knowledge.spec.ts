import type { Browser, Page } from "@playwright/test";

import { join, makePerson, makeTeam, must, type Team } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask as askModel, makeKey, useThePretendProvider, useTool } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");

/** A real PDF, made by the browser itself. */
async function makePdf(browser: Browser, words: string): Promise<{ name: string; mimeType: string; buffer: Buffer }> {
  const page = await browser.newPage();
  await page.setContent(`<h1>Business trips</h1><p>${words}</p>`);
  const buffer = await page.pdf();
  await page.close();
  return { name: "trips.pdf", mimeType: "application/pdf", buffer };
}

test("a policy as a PDF is approved, and then another team's agent quotes it", async ({ page, admin, enter }) => {
  const browser = page.context().browser();
  if (!browser) throw new Error("there is no browser");
  const { team, owner } = await makeTeam(admin.api, "Finance");
  const second = await makePerson(admin.api, "Mina");
  await join(owner, team, second, "Developer");

  await enter(owner, `/teams/${team.id}/knowledge`);
  await page.getByRole("button", { name: "New knowledge base" }).click();
  await dialog(page).getByLabel("Name").fill("trips");
  await dialog(page).getByLabel("What is written in it").fill("The rules for business trips");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Add" }).click();
  const name = await page.getByRole("heading", { level: 1 }).filter({ hasText: "trips" }).innerText();
  await page.getByRole("button", { name: "Add a document" }).click();
  await dialog(page).getByLabel("Name").fill("Business trips");
  await dialog(page)
    .getByLabel("File")
    .setInputFiles(await makePdf(browser, "A hotel may cost 4,000 rupees a night. Ask travel@tomato.example."));
  await dialog(page).getByRole("button", { name: "Add" }).click();
  await expect(page.getByText("Somebody else approves it, because it is from you")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("E-mail addresses (1)")).toBeVisible();
  await expectEverybodyCanUse(page);
  const address = new URL(page.url()).pathname;
  const base = address.split("/")[4] ?? "";

  await enter(second, address);
  await page.getByRole("button", { name: "Approve: version 1" }).click();
  await dialog(page).getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("counts today")).toBeVisible();
  await page.getByRole("link", { name: "All documents" }).click();
  const search = page.getByRole("region", { name: "Try a search" });
  await search.getByLabel("Question").fill("How much may a hotel cost?");
  await expect(async () => {
    await search.getByRole("button", { name: "Search" }).click();
    await expect(search.getByRole("status")).toContainText("4,000 rupees", { timeout: 2000 });
  }).toPass({ timeout: 15_000 });
  await expectEverybodyCanUse(page);

  // Another team, before and after everybody was given it.
  const other = await makeTeam(admin.api, "Support");
  const key = await makeKey(other.owner, other.team);
  const ask = () => useTool(key, name, "search", { question: "Which hotel may I book?" });
  expect(await ask()).not.toContain("4,000");
  await giveToEverybody(base, team);
  await expect(async () => expect(await ask()).toMatch(/\[\w{6}] Business trips, version 1/)).toPass({
    timeout: 10_000,
  });

  // If it becomes confidential, no model for internal data may read it, for the rest of the conversation.
  useThePretendProvider(other.team);
  const inConversation = { headers: { "X-Tomato-Session": "monday" } };
  expect((await askModel(key, inConversation)).status).toBe(200);
  const secret = { description: "The rules for business trips", data_level: "confidential" as const, enabled: true };
  const params = { path: { team_id: team.id, base_id: base } };
  must(await owner.api.PUT("/api/teams/{team_id}/knowledge/{base_id}", { params, body: secret }));
  await expect(async () => {
    expect(await useTool(key, name, "search", { question: "Which hotel?" }, "monday")).toContain("4,000");
    const refused = await askModel(key, inConversation);
    expect([refused.status, refused.text]).toEqual([403, expect.stringContaining("a tool has said")]);
  }).toPass({ timeout: 10_000 });
  expect((await askModel(key)).status).toBe(200);

  async function giveToEverybody(thing_id: string, { id: team_id }: Team) {
    const body = { may: "use" as const, to_kind: "everyone" as const };
    const params = { path: { team_id, thing_id } };
    must(await owner.api.POST("/api/teams/{team_id}/things/{thing_id}/access", { params, body }));
  }
});
