import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam, must, PASSWORD, TEST_DOMAIN, TEST_SLUG } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider } from "./traffic";

/** The small window that is open. */
const dialog = (page: Page) => page.getByRole("dialog");
/** A line of a table. Only what can be seen counts: a closed window inside a line has texts too. */
const row = (page: Page, name: string) => page.getByRole("row", { name });
const random = () => Math.random().toString(36).slice(2, 10);

test("a new employee, from the first click of a platform admin to their own team", async ({ page, admin, enter }) => {
  const [email, team, slug] = [`noor-${random()}@${TEST_DOMAIN}`, `Menus ${random()}`, TEST_SLUG + random()];
  await enter(admin, "/");
  await page.getByRole("link", { name: "Users and roles" }).click();
  await page.getByRole("button", { name: "New account" }).click();
  await dialog(page).getByLabel("Name").fill("Noor");
  await dialog(page).getByLabel("Work email").fill(email);
  await dialog(page).getByRole("button", { name: "Create" }).click();
  const password = await dialog(page).getByTestId("secret").innerText();
  await dialog(page).getByRole("button", { name: "Close" }).click();
  await expect(row(page, email)).toContainText("temporary password");

  await page.getByRole("link", { name: "Teams and budget caps" }).click();
  await page.getByRole("button", { name: "New team" }).click();
  await dialog(page).getByLabel("Name", { exact: true }).fill(team);
  await dialog(page).getByLabel("Short name").fill(slug);
  await dialog(page).getByRole("button", { name: "Create" }).click();
  await page.getByRole("button", { name: `Give an admin: ${team}` }).click();
  await dialog(page)
    .getByLabel("Person")
    .selectOption({ label: `Noor, ${email}` });
  await dialog(page).getByRole("button", { name: "Make them admin" }).click();
  await expect(row(page, team)).toContainText("Noor");

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByLabel("New password").fill(PASSWORD);
  await page.getByLabel("The same again").fill(PASSWORD);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(`The Platform team made Noor an admin of this team`)).toBeVisible();
  await expect(page.getByRole("button", { name: `Team: ${team}` })).toBeVisible();
});

test("an admin adds somebody, changes their role and removes them", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const ravi = await makePerson(admin.api, "Ravi");
  await enter(owner, `/teams/${team.id}/people`);

  await page.getByRole("button", { name: "Add a person" }).click();
  await dialog(page).getByLabel("Email").fill("nobody@tomato.example");
  await dialog(page).getByRole("button", { name: "Add" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("Nobody has an account with this address.");
  await expect(dialog(page).getByLabel("Email")).toHaveValue("nobody@tomato.example");
  await dialog(page).getByLabel("Email").fill(ravi.email);
  await dialog(page).getByLabel("Role").selectOption("Viewer");
  await expectEverybodyCanUse(page);
  await dialog(page).getByRole("button", { name: "Add" }).click();
  await expect(dialog(page)).toBeHidden();
  await expect(row(page, ravi.email)).toContainText("Viewer");

  await page.getByRole("button", { name: "Change role: Ravi" }).click();
  await dialog(page).getByLabel("Role").selectOption("Manager");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, ravi.email)).toContainText("Manager");

  await page.getByRole("button", { name: "Remove: Ravi" }).click();
  await dialog(page).getByRole("button", { name: "Remove" }).click();
  await expect(row(page, ravi.email)).toHaveCount(0);

  // The database itself keeps the last admin of a team.
  await page.getByRole("button", { name: "Remove: Asha" }).click();
  await dialog(page).getByRole("button", { name: "Remove" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("A team needs at least one admin");
});

test("a role of one's own is made, changed and removed", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  await enter(owner, `/teams/${team.id}/people`);
  await page.getByRole("button", { name: "New role" }).click();
  await dialog(page).getByLabel("Name").fill("Night shift");
  await dialog(page).getByLabel("See usage, cost and traces").check();
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "Night shift")).toContainText(/1 of \d+/);

  await page.getByRole("button", { name: "Change: Night shift" }).click();
  await expect(dialog(page).getByLabel("See usage, cost and traces")).toBeChecked();
  await dialog(page).getByLabel("Change guardrails").check();
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(row(page, "Night shift")).toContainText(/2 of \d+/);

  await page.getByRole("button", { name: "Remove: Night shift" }).click();
  await dialog(page).getByRole("button", { name: "Remove" }).click();
  await expect(row(page, "Night shift")).toHaveCount(0);
});

test("a key is shown once, works, and stops when it is revoked", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  await enter(owner, `/teams/${team.id}/keys`);
  await page.getByRole("button", { name: "New application" }).click();
  await dialog(page).getByLabel("Name").fill("refund-agent");
  await dialog(page).getByLabel("Who answers for it").selectOption("Asha");
  await dialog(page).getByRole("button", { name: "Create" }).click();
  await page.getByRole("button", { name: "New key" }).click();
  await dialog(page).getByLabel("Name").fill("Refund agent, live");
  await dialog(page).getByLabel("Application").selectOption("refund-agent");
  await dialog(page).getByLabel("Environment").selectOption("Production");
  await dialog(page).getByLabel("Role").selectOption("Developer");
  await dialog(page).getByLabel("Requests a minute").fill("many");
  await dialog(page).getByRole("button", { name: "Create" }).click();
  await expect(dialog(page).getByRole("alert")).toContainText("Please write a whole number");
  await dialog(page).getByLabel("Requests a minute").fill("600");
  await dialog(page).getByRole("button", { name: "Create" }).click();
  const key = await dialog(page).getByTestId("secret").innerText();
  await dialog(page).getByRole("button", { name: "Close" }).click();
  expect((await ask(key)).status).toBe(200);

  await page.reload();
  await expect(row(page, "Refund agent, live")).toContainText("600");
  await expect(page.locator("body")).not.toContainText(key);

  await page.getByRole("button", { name: "Revoke: Refund agent, live" }).click();
  await dialog(page).getByRole("button", { name: "Revoke" }).click();
  await expect(row(page, "Refund agent, live")).toContainText("revoked");
  await expect(async () => {
    const body = JSON.stringify({ model: "auto", messages: [{ role: "user", content: "Hello" }] });
    const headers = { Authorization: `Bearer ${key}`, "Content-Type": "application/json" };
    const gateway = process.env.GATEWAY_URL ?? "http://localhost:8090";
    expect((await fetch(`${gateway}/v1/chat/completions`, { method: "POST", headers, body })).status).toBe(401);
  }).toPass({ timeout: 2_000 });
});

test("a developer has a personal key and cannot touch those of applications", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const ravi = await makePerson(admin.api, "Ravi");
  await join(owner, team, ravi, "Developer");
  await makeKey(owner, team);
  await enter(ravi, `/teams/${team.id}/keys`);
  await expect(page.getByRole("button", { name: "New key" })).toHaveCount(0);
  await expect(row(page, "Key of refund-agent").getByRole("button")).toHaveCount(0);

  await page.getByRole("button", { name: "New personal key" }).click();
  await dialog(page).getByLabel("Name").fill("My laptop");
  await dialog(page).getByRole("button", { name: "Create" }).click();
  await expect(dialog(page).getByTestId("secret")).toHaveText(/^tmt_/);
  await dialog(page).getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "Revoke: My laptop" }).click();
  await dialog(page).getByRole("button", { name: "Revoke" }).click();
  await expect(row(page, "My laptop")).toContainText("revoked");
});

test("somebody who only looks can ask their assistant about the numbers", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const vera = await makePerson(admin.api, "Vera");
  await join(owner, team, vera, "Viewer");
  await enter(vera, `/teams/${team.id}/keys`);
  await expect(page.getByRole("button", { name: "New personal key" })).toHaveCount(0);

  await page.getByRole("button", { name: "New report key" }).click();
  await dialog(page).getByLabel("Name").fill("My assistant");
  await dialog(page).getByRole("button", { name: "Create" }).click();
  const secret = await dialog(page).getByTestId("secret").textContent();
  await dialog(page).getByRole("button", { name: "Close" }).click();
  await expect(row(page, "My assistant")).toContainText("only reports");
  await expect(page.getByRole("region", { name: "Ask your assistant" })).toContainText("/mcp/tomato");

  // The answer comes the whole way: from the proxy, the tool gateway and the control plane.
  const gateway = process.env.GATEWAY_URL ?? "http://localhost:8090";
  const ask = async (address: string) => {
    const headers = {
      Authorization: `Bearer ${secret}`,
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
    };
    const params = { name: "spend_and_usage", arguments: { from: "today", by: "model" } };
    const body = JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params });
    const answer = await fetch(`${gateway}${address}`, { method: "POST", headers, body });
    return { status: answer.status, text: await answer.text() };
  };
  await expect.poll(async () => (await ask("/mcp/tomato")).text, { timeout: 5_000 }).toContain("spent_inr");
  expect((await ask("/v1/chat/completions")).status).toBe(403);

  await page.getByRole("button", { name: "Revoke: My assistant" }).click();
  await dialog(page).getByRole("button", { name: "Revoke" }).click();
  await expect.poll(async () => (await ask("/mcp/tomato")).status, { timeout: 5_000 }).toBe(401);
});

test("a team sets its budget up to the cap", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const path = { team_id: team.id, period: "month" as const };
  const body = { cap_micro_inr: 50_000_000_000 };
  must(await admin.api.PUT("/api/platform/teams/{team_id}/caps/{period}", { params: { path }, body }));

  await enter(owner, `/teams/${team.id}/budgets`);
  const month = page.getByRole("region", { name: "Each month" });
  await month.getByRole("button", { name: "Change: Each month" }).click();
  for (const [typed, said] of [
    ["much", "Please write an amount in rupees"],
    ["60,000", "cap"],
  ] as const) {
    await dialog(page).getByLabel("Rupees").fill(typed);
    await dialog(page).getByRole("button", { name: "Save" }).click();
    await expect(dialog(page).getByRole("alert")).toContainText(said);
  }
  await dialog(page).getByLabel("Rupees").fill("30,000.50");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(month).toContainText("of ₹30,001"); // rounded for the eye
  await month.getByRole("button", { name: "Change: Each month" }).click();
  await expect(dialog(page).getByLabel("Rupees")).toHaveValue("30000.5"); // and kept as it was typed
});

test("guardrails are saved, and count for the next request", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  expect((await ask(key, { question: "Which lottery ticket?" })).status).toBe(200);
  await enter(owner, `/teams/${team.id}/guardrails`);
  await page.getByLabel("Blocked topics").fill("lottery\n\n  medical advice  ");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toContainText("Saved.");
  await expect(async () => {
    expect((await ask(key, { question: "Which lottery ticket?" })).status).toBe(400);
  }).toPass({ timeout: 2_000 });
  await page.reload();
  await expect(page.getByLabel("Blocked topics")).toHaveValue("lottery\nmedical advice");
});

test("a Viewer can look at everything and has nothing to press", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const viewer = await makePerson(admin.api, "Kabir");
  await join(owner, team, viewer, "Viewer");
  for (const name of ["people", "keys", "budgets", "guardrails"]) {
    await enter(viewer, `/teams/${team.id}/${name}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    // Only a key for their own assistant, which reads what they can see here. The other buttons choose a text to copy.
    const buttons = page.getByRole("main").getByRole("button");
    await expect(
      buttons.filter({ hasNotText: /^(New report key|Copy|Claude Code|Cursor|VS Code|Python)$/ }),
    ).toHaveCount(0);
    await expect(buttons.filter({ hasText: "New report key" })).toHaveCount(name === "keys" ? 1 : 0);
  }
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`everybody can use the pages for people, keys, budgets and guardrails, ${colorScheme}`, async ({
    page,
    admin,
    enter,
  }) => {
    const { team, owner } = await makeTeam(admin.api, "Refunds");
    await makeKey(owner, team);
    await page.emulateMedia({ colorScheme });
    for (const name of ["people", "keys", "budgets", "guardrails"]) {
      await enter(owner, `/teams/${team.id}/${name}`);
      await expectEverybodyCanUse(page);
    }
    for (const name of ["people", "keys", "teams"]) {
      await enter(admin, "/");
      await page.goto(new URL(page.url()).pathname.replace("overview", name));
      await expectEverybodyCanUse(page);
    }
  });
}
