import type { Page } from "@playwright/test";

import { makeTeam, must } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { useThePretendProvider } from "./traffic";

/** With PICTURES=folder, a picture of each page, for whoever wants to look at them. */
async function keepPicture(page: Page, name: string) {
  if (process.env.PICTURES) await page.screenshot({ path: `${process.env.PICTURES}/${name}.png`, fullPage: true });
}

const dialog = (page: Page) => page.getByRole("dialog");
const ALWAYS = "This is a fixed answer from the mock provider."; // what the pretend models say

test("two versions of a prompt are compared on two models", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Judges");
  useThePretendProvider(team);
  const inTeam = { path: { team_id: team.id } };
  const wish = { name: "reply", description: "" };
  const prompt = must(await owner.api.POST("/api/teams/{team_id}/prompts", { params: inTeam, body: wish }));
  for (const text of ["Answer {{customer}}.", "Answer {{customer}} in a kind way."]) {
    const params = { path: { team_id: team.id, prompt_id: prompt.id } };
    const body = { messages: [{ role: "system" as const, content: text }], usual: {}, note: "" };
    must(await owner.api.POST("/api/teams/{team_id}/prompts/{prompt_id}/versions", { params, body }));
  }

  await enter(owner, `/teams/${team.id}/evaluations`);
  await expect(page.getByText("No comparison yet")).toBeVisible();
  await expectEverybodyCanUse(page);
  await page.getByRole("button", { name: "New data set" }).click();
  await dialog(page).getByLabel("Name").fill("Refund questions");
  await dialog(page).getByRole("button", { name: "Go on" }).click();

  await page.getByRole("button", { name: "Add a question" }).click();
  await dialog(page).getByLabel("Variables of the prompt").fill("customer = Asha");
  await dialog(page).getByLabel("What the user writes").fill("Where is my money?");
  await dialog(page).getByLabel("Expected answer").fill(ALWAYS);
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Add it" }).click();
  await expect(page.getByRole("row", { name: /Where is my money/ })).toBeVisible();

  await page.getByRole("button", { name: "Add from a file" }).click();
  const table = `customer,message,expected\nRavi,"Late, and cold","We are sorry"\nMeera,Thanks!,${ALWAYS}\n`;
  await dialog(page)
    .getByLabel("File")
    .setInputFiles({ name: "questions.csv", mimeType: "text/csv", buffer: Buffer.from(table) });
  await dialog(page).getByRole("button", { name: "Add them" }).click();
  await expect(page.getByRole("row", { name: /Late, and cold/ })).toBeVisible();
  await keepPicture(page, "dataset");
  await expectEverybodyCanUse(page);

  await page.waitForTimeout(1500); // the gateways learn about a version within a second
  await page.getByRole("link", { name: "Compare with it" }).click();
  await page.getByRole("button", { name: "Show versions" }).click();
  await page.getByRole("checkbox", { name: "mock-a-ok" }).check();
  await page.getByRole("checkbox", { name: "mock-b-ok" }).check();
  await keepPicture(page, "evaluation-new");
  await expectEverybodyCanUse(page);
  await page.getByRole("button", { name: "Start" }).click();

  await expect(page.getByText("12 of 12 answers")).toBeVisible({ timeout: 30_000 });
  const found = page.getByRole("region", { name: "Table: Versions and models" });
  await expect(found.getByRole("row")).toHaveCount(5); // with the head
  await expect(found.getByRole("row", { name: /Version 2 mock-a-ok 67% 2 of 3 0/ })).toBeVisible();
  await expect(found.getByRole("row", { name: /₹0\.0/ })).toHaveCount(4);
  await expect(page.getByText("Another text").first()).toBeVisible();
  await keepPicture(page, "evaluation");
  await expectEverybodyCanUse(page);

  await page.getByRole("link", { name: "Open the request" }).first().click();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.goto(`/teams/${team.id}/evaluations`);
  await expect(page.getByRole("row", { name: /12 of 12/ })).toBeVisible();
  await expectEverybodyCanUse(page);
});
