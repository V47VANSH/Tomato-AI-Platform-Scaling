import { execFileSync } from "node:child_process";

import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, must } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { makeKey, useThePretendProvider } from "./traffic";

const conversation = (page: Page) => page.getByRole("log", { name: "Conversation" });
const firstAnswer = (page: Page) => conversation(page).locator("p.whitespace-pre-wrap").nth(1); // the question is 0

async function send(page: Page, text: string): Promise<void> {
  await page.getByLabel("Your message").fill(text);
  await page.getByLabel("Your message").press("Enter");
}

/** The gateways know a new team within two seconds. Until then they refuse its question, and a person asks again. */
async function sendFirst(page: Page, text: string): Promise<void> {
  const beginAgain = page.getByRole("button", { name: "Begin a new one" });
  await expect(async () => {
    if (await beginAgain.isVisible()) await beginAgain.click();
    await send(page, text);
    await expect(firstAnswer(page)).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 15_000 });
}

test("a question is answered, with its cost and a way to its trace", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  await enter(owner, `/teams/${team.id}/models`);
  await page.getByRole("link", { name: "Try it: mock-b-ok" }).click();
  await expect(page.getByLabel("Model or virtual model")).toHaveValue("mock-b-ok");
  await page.getByLabel("Instructions").fill("Be short.");
  await sendFirst(page, "Where is my order?");

  await expect(conversation(page)).toContainText(/mock-b-ok of mock-b.*first word.*tokens read.*₹0\.00/);
  await send(page, "And now?");
  await expect(conversation(page).getByRole("link", { name: "Open the request" })).toHaveCount(2);
  await conversation(page).getByRole("link", { name: "Open the request" }).first().click();
  await expect(page.getByRole("region", { name: "Who asked" })).toContainText("a pass of the console");
  await expect(page.getByRole("region", { name: "Who asked" })).toContainText("playground, development");
});

test("an answer appears word by word, and Stop ends it, also at the provider", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  await enter(owner, `/teams/${team.id}/playground`);
  await page.getByLabel("Model or virtual model").selectOption("mock-a-long"); // it talks for a minute, longer than a test may take
  await sendFirst(page, "Tell me a story.");
  const length = async () => (await firstAnswer(page).innerText()).length;
  const early = await length();
  await expect.poll(length).toBeGreaterThan(early);
  // With the keyboard: a click waits until the button stands still, and the growing answer moves it.
  await page.getByRole("button", { name: "Stop" }).press("Enter");
  await expect(conversation(page)).toContainText("Stopped.");
  await conversation(page).getByRole("link", { name: "Open the request" }).click();
  await expect(page.getByRole("region", { name: "Attempts", exact: true })).toContainText("the caller hung up");
});

test("what goes wrong is said in the words of the gateway", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const params = { path: { team_id: team.id } };
  const body = { pii_mode: "redact" as const, blocked_topics: ["lottery"], schema_repair: true };
  must(await owner.api.PUT("/api/teams/{team_id}/guardrails", { params, body }));
  await enter(owner, `/teams/${team.id}/playground`);
  await expect(async () => {
    await send(page, "Which lottery ticket?");
    await expect(conversation(page).getByRole("alert").last()).toContainText("does not allow the topic", {
      timeout: 2_000,
    });
  }).toPass({ timeout: 15_000 });

  await page.getByRole("button", { name: "Begin a new one" }).click();
  await page.getByLabel("Model or virtual model").selectOption("mock-a-breaks-midway");
  await send(page, "Hello");
  await expect(conversation(page).getByRole("alert")).toContainText("broke off");

  await page.getByRole("button", { name: "Begin a new one" }).click();
  await page.getByLabel("Model or virtual model").selectOption("auto");
  await send(page, "Call me: 98765 43210");
  await expect(conversation(page)).toContainText("found 1 × phone number");
});

test("the code on the page runs as it stands", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const env = { ...process.env, TOMATO_API_KEY: await makeKey(owner, team) };
  await enter(owner, `/teams/${team.id}/playground`);
  await page.getByLabel("Temperature").fill("0.2");
  await sendFirst(page, `It's late, "why"?`); // when the gateways know the team, they know its key as well

  const run = async (language: string, program: string, args: string[]) => {
    await page.getByRole("button", { name: language, exact: true }).click();
    const code = await page.getByRole("region", { name: `${language} code` }).innerText();
    return execFileSync(program, args, { input: code, env, encoding: "utf8", stdio: "pipe" });
  };
  expect(JSON.parse(await run("curl", "bash", ["-s"])).model).toBe("mock-a-ok");
  expect((await run("JavaScript", "node", ["--input-type=module", "-"])).trim()).not.toBe("");
  const withLibrary = [
    "run",
    "--no-project",
    "--with-requirements",
    "../tests/contract/requirements.txt",
    "python",
    "-",
  ];
  expect((await run("Python", "uv", withLibrary)).trim()).not.toBe("");
});

test("no other website and nobody without the right can ask", async ({ page, admin, enter, baseURL }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const viewer = await makePerson(admin.api, "Kabir");
  await join(owner, team, viewer, "Viewer");
  const question = { model: "auto", messages: [{ role: "user", content: "Hello" }] };
  const ask = async (headers: Record<string, string>) => {
    const data = JSON.stringify({ team: team.id, conversation: "1", question });
    const answer = await page.request.post("/api/playground", { headers, data });
    return [answer.status(), answer.ok() ? "" : (await answer.json()).error.message];
  };
  const ours = { Origin: baseURL! };

  expect(await ask(ours)).toEqual([401, "Your session has ended. Please sign in again."]);
  await enter(owner, "/");
  expect(await ask({ Origin: "https://evil.example" })).toEqual([403, "Only the console itself can ask here."]);
  await expect.poll(async () => (await ask(ours))[0]).toBe(200); // as soon as the gateways know the team
  await enter(viewer, `/teams/${team.id}/playground`);
  await expect(page.getByRole("main")).toContainText("Make a personal key for development, and use the playground");
  expect((await ask(ours))[0]).toBe(403);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`everybody can use the playground, ${colorScheme}`, async ({ page, admin, enter }) => {
    const { team, owner } = await makeTeam(admin.api, "Refunds");
    useThePretendProvider(team);
    await page.emulateMedia({ colorScheme });
    await enter(owner, `/teams/${team.id}/playground`);
    await sendFirst(page, "Where is my order?");
    await expect(conversation(page).getByRole("link", { name: "Open the request" })).toBeVisible();
    await expectEverybodyCanUse(page);
  });
}
