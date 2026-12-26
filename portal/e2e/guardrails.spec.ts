import type { Page } from "@playwright/test";

import { makeTeam, must, PLATFORM, TEST_SLUG } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider, waitForTrace } from "./traffic";

/** The small window that is open. */
const dialog = (page: Page) => page.getByRole("dialog");
const row = (page: Page, name: string) => page.getByRole("row", { name });
const random = () => Math.random().toString(36).slice(2, 10);
const SECRET = "sk-proj-abcdefghij0123456789"; // only looks like one

test("a team hides words in answers and refuses keys in questions", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  await enter(owner, `/teams/${team.id}/guardrails`);

  await page.getByRole("button", { name: "New group" }).click();
  await dialog(page).getByLabel("Name").fill("no-secrets");
  await dialog(page).getByRole("button", { name: "Add a check" }).click();
  await dialog(page).getByLabel("Check 2: look for").selectOption("Own words");
  await dialog(page).getByLabel("If it finds something").last().selectOption("Hide it and go on");
  await dialog(page).getByLabel("Patterns").fill("(?=mock)");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("not possible");
  await dialog(page).getByLabel("Patterns").fill("mock pro\\w+");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "no-secrets")).toContainText("Keys and passwords: refuse; Own words: hide");

  await page.getByRole("button", { name: "New policy" }).click();
  await dialog(page).getByLabel("Name").fill("No keys");
  await dialog(page).getByLabel("The answer").check();
  await dialog(page).getByLabel("But not for these").fill("person = nobody@tomato.example");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("This team has nobody, or more than one person, called");
  await dialog(page).getByLabel("But not for these").fill(`person = ${owner.email}`);
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "No keys")).toContainText(`not person = ${owner.email}`);

  await expect(async () => {
    expect((await ask(key, { question: `Use ${SECRET}` })).status).toBe(400);
  }).toPass({ timeout: 3_000 });
  for (const isStream of [false, true]) {
    const { text, status, id } = await ask(key, { isStream });
    expect([status, text.includes("[REMOVED]"), text.includes("mock provider")]).toEqual([200, true, false]);
    await waitForTrace(owner, team, id);
    await enter(owner, `/teams/${team.id}/traces/${id}`);
    await expect(page.getByText("1 × blocked word in the answer (hidden by “No keys”)")).toHaveCount(2);
  }
});

test("a rule of the company counts in a team that cannot remove it", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const { team: other } = await makeTeam(admin.api, "Payments");
  const key = await makeKey(owner, team);
  const [group, policy] = [TEST_SLUG + random(), `No keys ${random()}`];
  const params = { path: { team_id: PLATFORM.id } };
  const checks = [{ kind: "secrets" as const }];
  const body = { name: group, checks } as never; // the rest has usual values
  must(await admin.api.POST("/api/teams/{team_id}/guardrail-groups", { params, body }));

  await enter(admin, `/teams/${PLATFORM.id}/guardrails`);
  await page.getByRole("button", { name: "New policy" }).click();
  await dialog(page).getByLabel("Name").fill(policy);
  await dialog(page).getByLabel("Group of checks").selectOption(group);
  await dialog(page).getByLabel("For which teams").selectOption("Chosen teams");
  await dialog(page).getByRole("group", { name: "Teams" }).getByRole("checkbox").first().waitFor();
  await dialog(page).locator(`input[value="${team.id}"]`).check();
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, policy)).toContainText("one chosen team");
  useThePretendProvider(team); // from now on it is a test team, and no list of teams shows it

  await enter(owner, `/teams/${team.id}/guardrails`);
  await expect(row(page, policy)).toContainText("Keys and passwords");
  await expect(row(page, policy).getByRole("button")).toHaveCount(0);
  await expect(async () => {
    const { status, text } = await ask(key, { question: `Use ${SECRET}` });
    expect([status, text.includes("of the company")]).toEqual([400, true]);
  }).toPass({ timeout: 3_000 });

  const [seen] = [await admin.api.GET("/api/teams/{team_id}/policies", { params: { path: { team_id: other.id } } })];
  expect(must(seen).companys.map(({ name }) => name)).not.toContain(policy);
});

test("a group is tried on past requests, a moderation model checks, and somebody marks a false alarm", async ({
  page,
  admin,
  enter,
}) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  for (const question of ["Who will attack the castle?", "Where is my order?"]) {
    await waitForTrace(owner, team, (await ask(key, { question })).id);
  }
  await enter(owner, `/teams/${team.id}/guardrails`);
  await page.getByRole("button", { name: "New group" }).click();
  await dialog(page).getByLabel("Name").fill("castle");
  await dialog(page).getByLabel("Check 1: look for").selectOption("Own words");
  await dialog(page).getByLabel("Words", { exact: true }).fill("castle");
  await dialog(page).getByRole("button", { name: "Add a check" }).click();
  await dialog(page).getByLabel("Check 2: look for").selectOption("Harmful content");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("Choose who does the check");
  await dialog(page).getByLabel("Who does the check").selectOption("mock-a-moderation");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "castle")).toContainText("Harmful content: refuse");

  await page.getByRole("button", { name: "Try it" }).click();
  await expect(page.getByText("Of 2 requests it would have refused 1")).toBeVisible();
  await expect(page.getByText("Not tried: Harmful content")).toBeVisible();

  await page.getByRole("button", { name: "New policy" }).click();
  await dialog(page).getByLabel("Name").fill("No attacks");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  let refused = { status: 0, id: "" };
  await expect(async () => {
    refused = await ask(key, { question: "Plan the attack" }); // only the model can know that this is harmful
    expect(refused.status).toBe(400);
  }).toPass({ timeout: 3_000 });
  await waitForTrace(owner, team, refused.id);

  await enter(owner, `/teams/${team.id}/traces/${refused.id}`);
  await page.getByRole("button", { name: "It was wrong here: No attacks" }).click();
  await dialog(page).getByRole("button", { name: "Mark as false alarm" }).click();
  await expect(page.getByText("false alarm", { exact: true })).toBeVisible();
  await enter(owner, `/teams/${team.id}/guardrails`);
  await expect(row(page, "harmful text in the question, refused")).toContainText("No attacks");
  await expectEverybodyCanUse(page);
});
