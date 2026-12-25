import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider } from "./traffic";

/** With PICTURES=folder, a picture of each page, for whoever wants to look at them. */
async function keepPicture(page: Page, name: string) {
  if (process.env.PICTURES) await page.screenshot({ path: `${process.env.PICTURES}/${name}.png`, fullPage: true });
}

const dialog = (page: Page) => page.getByRole("dialog");

test("a prompt is written, tried, approved by a second person, and used without a restart", async ({
  page,
  admin,
  enter,
}) => {
  const { team, owner } = await makeTeam(admin.api, "Words");
  useThePretendProvider(team);
  const [asha, ravi] = [await makePerson(admin.api, "Asha"), await makePerson(admin.api, "Ravi")];
  await join(owner, team, asha, "Manager");
  await join(owner, team, ravi, "Manager");
  const key = await makeKey(owner, team);

  await enter(asha, `/teams/${team.id}/prompts`);
  await page.getByRole("button", { name: "New prompt" }).click();
  await dialog(page).getByLabel("Name").fill("reply");
  await dialog(page).getByLabel("What it is for").fill("Answers about a refund");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Go on" }).click();

  await page.getByLabel("Text", { exact: true }).fill("You answer {{customer}} in {{language}}.");
  await page.getByLabel("language").fill("English");
  await page.getByLabel("What is new").fill("The first one");
  await expectEverybodyCanUse(page);
  await keepPicture(page, "prompt-write");
  await page.getByRole("button", { name: "Save as a new version" }).click();
  await expect(page.getByRole("heading", { name: "The text of version 1" })).toBeVisible();
  const name = await page.getByRole("heading", { level: 1 }).innerText();
  await expectEverybodyCanUse(page);

  await page.waitForTimeout(1500); // the gateways learn about a version within a second
  await page.getByLabel("customer").fill("Meera");
  await page.getByLabel("What the user writes").fill("Where is my money?");
  await page.getByRole("button", { name: "Try it" }).click();
  await expect(page.getByRole("link", { name: "Open the request" })).toBeVisible({ timeout: 15_000 });
  await expectEverybodyCanUse(page);

  const wish = { prompt: { name, variables: { customer: "Meera" } } };
  const early = await ask(key, { tomato: wish });
  expect(early.status).toBe(400);
  expect(early.text).toContain("production");

  await page.getByRole("button", { name: "Release: version 1" }).click();
  await dialog(page).getByLabel("Why").fill("Our first one");
  await dialog(page).getByRole("button", { name: "Ask for it" }).click();
  await expect(page.getByText("Version 1 waits for somebody")).toBeVisible();
  await expectEverybodyCanUse(page);

  await enter(ravi, `/teams/${team.id}/change-requests`);
  const request = page.getByRole("listitem", { name: `Version 1 of the prompt ${name} in production` });
  await expectEverybodyCanUse(page);
  await keepPicture(page, "prompt-request");
  await request.getByRole("button", { name: "Approve" }).click();
  await dialog(page).getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Approved by Ravi")).toBeVisible();
  await expect(async () => expect((await ask(key, { tomato: wish })).status).toBe(200)).toPass({ timeout: 5000 });

  // The second version needs something that no program says yet.
  await page.goto(`/teams/${team.id}/prompts`);
  await expectEverybodyCanUse(page);
  await page.getByRole("link", { name, exact: true }).click();
  await page.getByRole("link", { name: "New version" }).click();
  await page.getByLabel("Text", { exact: true }).fill("You answer {{customer}} in {{language}} about {{city}}.");
  await page.getByRole("button", { name: "Save as a new version" }).click();
  await expect(page.getByRole("region", { name: "Different from version 1" })).toContainText("{{city}}");
  await keepPicture(page, "prompt-versions");
  await expectEverybodyCanUse(page);
  await page.getByRole("button", { name: "Release: version 2" }).click();
  await expect(dialog(page).getByText("It needs “city”")).toBeVisible();
  await expectEverybodyCanUse(page);
});

test("another team neither sees a prompt nor can use it", async ({ page, admin, enter }) => {
  const [ours, theirs] = [await makeTeam(admin.api, "Ours"), await makeTeam(admin.api, "Theirs")];
  useThePretendProvider(theirs.team);
  const params = { path: { team_id: ours.team.id } };
  const body = { name: "secret-plan", description: "" };
  const { data } = await ours.owner.api.POST("/api/teams/{team_id}/prompts", { params, body });
  const { data: all } = await ours.owner.api.GET("/api/teams/{team_id}/prompts", { params });
  const name = all!.find((prompt) => prompt.id === data!.id)!.name;

  await enter(theirs.owner, `/teams/${theirs.team.id}/prompts`);
  await expect(page.getByText("No prompt yet")).toBeVisible();
  await page.goto(`/teams/${theirs.team.id}/prompts/${data!.id}`);
  await expect(page.getByRole("heading", { level: 1 })).not.toContainText("secret-plan");
  const answer = await ask(await makeKey(theirs.owner, theirs.team), { tomato: { prompt: { name } } });
  expect(answer.status).toBe(400);
});
