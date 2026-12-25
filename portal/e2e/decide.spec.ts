import type { Page } from "@playwright/test";

import { run } from "./database";
import { join, makePerson, makeTeam, must, type Person, type Team } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider, waitForTrace } from "./traffic";

const PLATFORM: Team = { id: "00000000-0000-7000-8000-000000000001", name: "Platform" };
const RUPEE = 1_000_000;

const dialog = (page: Page) => page.getByRole("dialog");

/** A team whose budget of the month has a cap of ₹50,000, and that wants ₹80,000. */
async function makeTeamWithAWish(admin: Person) {
  const { team, owner } = await makeTeam(admin.api, `Refunds ${Math.random().toString(36).slice(2, 8)}`);
  const path = { team_id: team.id, period: "month" as const };
  const cap = { cap_micro_inr: 50_000 * RUPEE };
  must(await admin.api.PUT("/api/platform/teams/{team_id}/caps/{period}", { params: { path }, body: cap }));
  const body = { period: "month" as const, cap_micro_inr: 80_000 * RUPEE, note: `The festival of ${team.name}` };
  const params = { path: { team_id: team.id } };
  must(await owner.api.POST("/api/teams/{team_id}/change-requests/bigger-caps", { params, body }));
  const wish = (page: Page) => page.getByRole("listitem").filter({ hasText: body.note });
  return { team, owner, wish };
}

test("a team asks for a bigger cap, and somebody of the Platform team approves it", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, `Refunds ${Math.random().toString(36).slice(2, 8)}`);
  const path = { team_id: team.id, period: "month" as const };
  const cap = { cap_micro_inr: 50_000 * RUPEE };
  must(await admin.api.PUT("/api/platform/teams/{team_id}/caps/{period}", { params: { path }, body: cap }));

  await enter(owner, `/teams/${team.id}/budgets`);
  const month = page.getByRole("region", { name: "Each month" });
  await month.getByRole("button", { name: "Ask for a bigger cap" }).click();
  await dialog(page).getByLabel("New cap in ₹").fill("80,000");
  await dialog(page).getByLabel("Why").fill(`Festival weekend of ${team.name}`);
  await dialog(page).getByRole("button", { name: "Ask" }).click();
  await month.getByRole("link", { name: "₹80,000 was asked for and waits." }).click();
  await expect(page.getByRole("region", { name: "Waiting" })).toContainText("instead of ₹50,000");
  await expect(page.getByRole("main").getByRole("button", { name: /Approve|Refuse/ })).toHaveCount(0);

  await enter(admin, `/teams/${PLATFORM.id}/overview`);
  await page.getByRole("link", { name: /for a decision/ }).click();
  const wish = page.getByRole("listitem").filter({ hasText: `Festival weekend of ${team.name}` });
  await expect(wish).toContainText(`${team.name}: Asha`);
  await wish.getByRole("button", { name: "Approve" }).click();
  await dialog(page).getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("region", { name: "Decided" })).toContainText(`Festival weekend of ${team.name}`);

  await enter(owner, `/teams/${team.id}/budgets`);
  await expect(month).toContainText("allows at most ₹80,000");
  await page.goto(`/teams/${team.id}/audit-log`);
  await expect(page.getByRole("row", { name: "Cap set" }).first()).toContainText("₹50,000 → ₹80,000");
});

test("who refuses has to say why, and the team reads it", async ({ page, admin, enter }) => {
  const { team, owner, wish } = await makeTeamWithAWish(admin);
  await enter(admin, `/teams/${PLATFORM.id}/change-requests`);
  await wish(page).getByRole("button", { name: "Refuse" }).click();
  await dialog(page).getByRole("button", { name: "Refuse" }).click();
  await expect(dialog(page)).toBeVisible(); // the browser asks for the reason
  await dialog(page).getByLabel("Why").fill("Please use the cheap route first.");
  await dialog(page).getByRole("button", { name: "Refuse" }).click();
  await expect(dialog(page)).toBeHidden();

  await enter(owner, `/teams/${team.id}/change-requests`);
  await expect(wish(page)).toContainText("refused");
  await expect(wish(page)).toContainText("Please use the cheap route first.");
});

test("nobody decides about their own wish, but they can withdraw it", async ({ page, admin, enter }) => {
  const { owner, wish } = await makeTeamWithAWish(admin);
  await join(admin, PLATFORM, owner, "Admin"); // so they may decide about everybody else's
  await enter(owner, `/teams/${PLATFORM.id}/change-requests`);
  await expect(wish(page).getByRole("button", { name: /Approve|Refuse/ })).toHaveCount(0);
  await wish(page).getByRole("button", { name: "Withdraw" }).click();
  await dialog(page).getByRole("button", { name: "Withdraw" }).click();
  await expect(wish(page)).toContainText("withdrawn");
});

test("the audit log says who did what, and can be searched", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const ravi = await makePerson(admin.api, "Ravi");
  await join(owner, team, ravi, "Manager");
  const params = { path: { team_id: team.id } };
  const rules = { pii_mode: "block" as const, blocked_topics: ["lottery"], schema_repair: true };
  must(await ravi.api.PUT("/api/teams/{team_id}/guardrails", { params, body: rules }));
  await enter(owner, `/teams/${team.id}/audit-log`);

  const change = page.getByRole("row", { name: "Guardrail changed" });
  await expect(change).toContainText("Ravi");
  await expect(change).toContainText("pii mode: redact → block");
  await expect(page.getByRole("row", { name: "Added to the team" })).toContainText("role: Manager");
  await expect(page.getByRole("row", { name: "Made admin by the Platform team" })).toBeVisible();

  await page.getByLabel("About").selectOption("People");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(change).toHaveCount(0);
  await expect(page.getByRole("row", { name: "Added to the team" })).toBeVisible();
  await page.getByLabel("About").selectOption("Everything");
  await page.getByLabel("Done by").selectOption("Ravi");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(change).toBeVisible();
  await expect(page.getByRole("row")).toHaveCount(2); // with the names of the columns
});

test("a long audit log has pages", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const params = { path: { team_id: team.id } };
  for (let day = 1; day <= 55; day++) {
    const body = { pii_mode: "redact" as const, blocked_topics: [`topic ${day}`], schema_repair: true };
    must(await owner.api.PUT("/api/teams/{team_id}/guardrails", { params, body }));
  }
  await enter(owner, `/teams/${team.id}/audit-log`);
  await expect(page.getByRole("row")).toHaveCount(51);
  await page.getByRole("link", { name: "Older entries" }).click();
  await expect(page.getByRole("row", { name: "Team created" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Older entries" })).toHaveCount(0);
  await page.getByRole("link", { name: "Back to the newest" }).click();
  await expect(page.getByRole("row", { name: "topic 55" })).toBeVisible();
});

test("a changed entry is found", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team); // now it is a team of a test, and the control plane does not raise an alarm about it
  const params = { path: { team_id: team.id } };
  for (const pii_mode of ["block", "redact", "block"] as const) {
    const body = { pii_mode, blocked_topics: [], schema_repair: true };
    must(await owner.api.PUT("/api/teams/{team_id}/guardrails", { params, body }));
  }
  await enter(owner, `/teams/${team.id}/audit-log`);
  await page.getByRole("link", { name: "Check the chain" }).click();
  await expect(page.getByText("Checked 5 entries: none was changed or removed.")).toBeVisible();

  // Not even the administrator of the database can do this without switching the rules of the table off.
  run(`
    SET session_replication_role = replica;
    UPDATE audit.audit_log SET after = '{"pii_mode": "redact"}' WHERE id = (
      SELECT min(id) FROM audit.audit_log WHERE team_id = '${team.id}' AND action = 'guardrail.changed'
    );
  `);
  await page.reload();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("was changed, or the one before it is gone");
});

test("whoever reads the messages of a request is in the audit log", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const { id } = await ask(await makeKey(owner, team));
  await waitForTrace(owner, team, id);
  await enter(owner, `/teams/${team.id}/traces/${id}`);
  await page.getByRole("link", { name: "Read the messages" }).click();
  await expect(page.getByText("Where is my order?", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Audit log" }).click();
  await expect(page.getByRole("row", { name: "Messages of a request read" })).toContainText("Asha");
  await page.getByRole("link", { name: "Open the request" }).click();
  await expect(page).toHaveURL(new RegExp(id));
});

test("the platform has a log of its own", async ({ page, admin, enter }) => {
  await makePerson(admin.api, "Noor");
  await enter(admin, `/teams/${PLATFORM.id}/audit-log`);
  await expect(page.getByRole("row", { name: "Account created" }).first()).toBeVisible();
  await page.getByRole("link", { name: "This team" }).click();
  await expect(page.getByRole("row", { name: "Account created" })).toHaveCount(0);
  await expect(page.getByLabel("About")).not.toContainText("Accounts");
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`everybody can use the change requests and the audit log, ${colorScheme}`, async ({ page, admin, enter }) => {
    const { team, owner } = await makeTeamWithAWish(admin);
    await page.emulateMedia({ colorScheme });
    for (const [person, id] of [
      [owner, team.id],
      [admin, PLATFORM.id],
    ] as const) {
      await enter(person, `/teams/${id}/change-requests`);
      await expectEverybodyCanUse(page);
      await page.goto(`/teams/${id}/audit-log?check=1`);
      await expect(page.getByText(/none was changed or removed/)).toBeVisible();
      await expectEverybodyCanUse(page);
    }
  });
}
