import { randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

import type { Page } from "@playwright/test";

import { run } from "./database";
import { makeTeam, must, PLATFORM, SUPPORT_TEAM } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";

/** With PICTURES=folder, a picture of each page, for whoever wants to look at them. */
async function picture(page: Page, name: string): Promise<void> {
  if (process.env.PICTURES) await page.screenshot({ path: `${process.env.PICTURES}/${name}.png`, fullPage: true });
}

const MODEL = "mock-a-support";

// One after the other: in an empty database, two tests at once would both make the team of the chat, and one would fail.
test.describe.configure({ mode: "default" });

/** The platform has to run with tests/pretend-support.env, in which the chat has the key of this team. */
function prepare(): void {
  const command = "compose exec -T control-plane python -m control_plane.operate prepare-support";
  execFileSync("docker", [...command.split(" "), "--team", SUPPORT_TEAM, "--model", MODEL], {
    cwd: "..",
    stdio: "inherit",
  });
  run(`UPDATE control.teams SET is_eval = true WHERE slug = '${SUPPORT_TEAM}';`); // only test teams may ask the pretend provider
}

test("a small refund is made at once, and a large one waits for a person", async ({ page, context, admin, enter }) => {
  test.setTimeout(90_000);
  prepare();
  await page.goto("/sign-in");
  await page.getByRole("link", { name: "Talk to the refund agent" }).click();
  await expect(page).toHaveURL("/support");
  await expectEverybodyCanUse(page);
  await expect(page.getByRole("link", { name: "README of the code repository" })).toBeVisible();
  await picture(page, "support-entrance");
  await page.getByRole("button", { name: "Go on as Asha" }).click();
  await expect(page.getByText("Hello Asha!")).toBeVisible();
  const orders = page.getByRole("complementary", { name: "Your orders" });
  await expect(orders.getByRole("listitem")).toHaveCount(3);
  await expectEverybodyCanUse(page);
  await picture(page, "support-begin");

  await page.getByRole("button", { name: "The Gulab Jamun was missing" }).click();
  const refunds = page.getByRole("region", { name: /^Refund for TOM-/ });
  await expect(refunds).toHaveCount(1, { timeout: 30_000 });
  await expect(refunds.first()).toContainText("₹180");
  await expect(refunds.first()).toContainText("refunded");
  await expect(page.getByText("Your refund of ₹180: made.")).toBeVisible({ timeout: 15_000 });

  await page.getByLabel("Your message").fill("And the Margherita and the Garlic Bread came cold");
  await page.getByLabel("Your message").press("Enter");
  await expect(refunds).toHaveCount(2, { timeout: 30_000 });
  await expect(refunds.last()).toContainText("₹740");
  await expect(refunds.last()).toContainText("being checked");
  await expect(page.getByLabel("Your message")).toHaveValue("");
  await expectEverybodyCanUse(page);
  await picture(page, "support-waiting");
  const number = (await refunds.last().getAttribute("aria-label"))!.replace("Refund for ", "");

  // Somebody of the team decides in the console, and the customer sees it without doing anything.
  const desk = await context.newPage();
  const team = must(await admin.api.GET("/api/me")).teams.find((one) => one.slug === SUPPORT_TEAM)!;
  await enter(admin);
  await desk.goto(`/teams/${team.id}/approvals`);
  const waiting = desk.getByRole("listitem", { name: number });
  await expect(waiting).toContainText("Margherita");
  await expectEverybodyCanUse(desk);
  await picture(desk, "support-approvals");
  await waiting.getByRole("button", { name: "Approve" }).click();
  await desk.getByLabel("A word to the customer").fill("Sorry about the cold pizza!");
  await desk.getByRole("button", { name: "Refund", exact: true }).click();
  await expect(desk.getByRole("dialog")).toHaveCount(0);
  await page.goto("/support");
  await expect(refunds.last()).toContainText("refunded", { timeout: 15_000 });
  await expect(refunds.last()).toContainText("Sorry about the cold pizza!");
  await picture(page, "support-decided");

  // Nobody else has this conversation, and a visitor cannot open the console.
  await page.getByRole("button", { name: "Be somebody else" }).click();
  await page.getByRole("button", { name: "Go on as Meera" }).click();
  await expect(page.getByText("Hello Meera!")).toBeVisible();
  await expect(refunds).toHaveCount(0);
  await page.getByRole("button", { name: "The Party Biryani and the Kebab Platter" }).click();
  await expect(page.getByText(/only customer care can help/)).toBeVisible({ timeout: 30_000 });
  await expect(refunds).toHaveCount(0);
});

test("the Platform team decides which team may refund, and how much", async ({ page, admin, enter }) => {
  const { team } = await makeTeam(admin.api, `Refunds ${randomUUID().slice(0, 8)}`); // found in the list of all teams
  const open = page.getByRole("button", { name: `Refunds: ${team.name}` });
  const dialog = page.getByRole("dialog"); // the closed ones of all other teams are in the page too
  const serves = dialog.getByLabel("This team serves customers of Tomato");
  const forOneOrder = dialog.getByLabel("For one order", { exact: true });
  await enter(admin, `/teams/${PLATFORM.id}/teams`);

  await open.click();
  await serves.check();
  await forOneOrder.fill("300");
  await expectEverybodyCanUse(page);
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);

  await page.reload();
  await open.click();
  await expect(serves).toBeChecked();
  await expect(forOneOrder).toHaveValue("300");
});

test("the pass of a customer opens the chat, and no other door", async () => {
  prepare();
  const settings = readFileSync("../tests/pretend-support.env", "utf8");
  const read = (name: string) => new RegExp(`^${name}=(.+)$`, "m").exec(settings)![1]!;
  const call = (address: string, proof: string, body?: object) =>
    fetch(address, {
      method: body ? "POST" : "GET",
      headers: { Authorization: `Bearer ${proof}`, "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
    });
  const gateway = process.env.GATEWAY_URL ?? "http://localhost:8090";
  const controlPlane = process.env.CONTROL_PLANE_URL ?? "http://localhost:8000";
  const key = read("TOMATO_SUPPORT_KEY");
  const visit = await call(`${gateway}/v1/customers/visits`, key, { who: "asha", address: randomUUID() });
  const { customer_id } = await visit.json();
  const agent = read("TOMATO_SUPPORT_AGENT");
  const given = await call(`${gateway}/v1/customers/passes`, key, { agent, customer_id });
  const { secret } = await given.json();
  expect((await call(`${gateway}/v1/customers/chat`, secret)).status).toBe(200);

  const question = { model: "auto", messages: [{ role: "user", content: "Hi" }], input: "Hi", max_tokens: 5 };
  const doors: [string, object?][] = [
    ...["chat/completions", "responses", "messages", "embeddings"].map((name): [string, object] => [
      `${gateway}/v1/${name}`,
      question,
    ]),
    [`${gateway}/v1/models`],
    [`${gateway}/mcp/shop`, { jsonrpc: "2.0", id: 1, method: "tools/list" }],
    [`${gateway}/v1/agents/${agent}/runs`, { message: "Hi" }],
    [`${gateway}/v1/customers/passes`, { agent, customer_id }], // it cannot make itself last longer
    [`${controlPlane}/api/me`],
    [`${controlPlane}/api/teams/${PLATFORM.id}/requests`],
  ];
  for (const [address, body] of doors) {
    expect([address, (await call(address, secret, body)).status]).toEqual([address, 401]);
  }
});
