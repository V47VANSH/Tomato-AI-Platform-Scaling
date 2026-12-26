import { join, makePerson, makeTeam, must, type Person, type Team } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider, waitForTrace } from "./traffic";

/** Four requests: a good one, a stream, one whose first model fails, and one that a guardrail refuses. */
async function makeTraffic(owner: Person, team: Team) {
  useThePretendProvider(team);
  const params = { path: { team_id: team.id } };
  const body = { pii_mode: "redact" as const, blocked_topics: ["lottery"], schema_repair: true };
  must(await owner.api.PUT("/api/teams/{team_id}/guardrails", { params, body }));
  const key = await makeKey(owner, team);
  const good = await ask(key, {
    question: "My number is 9876543210. Where is my order?",
    headers: { "X-Tomato-Session": "chat-7" },
  });
  await ask(key, { isStream: true });
  const saved = await ask(key, { headers: { "X-Tomato-Chaos": "fail-provider=mock-a" } });
  const refused = await ask(key, { question: "Which lottery ticket shall I buy?" });
  expect([good, saved, refused].map(({ status }) => status)).toEqual([200, 200, 400]);
  for (const { id } of [good, saved, refused]) await waitForTrace(owner, team, id);
  return { good, saved, refused };
}

test("a team sees its requests, from the sum down to one attempt", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const { good, saved, refused } = await makeTraffic(owner, team);

  await enter(owner, `/teams/${team.id}/overview?span=hour`);
  const tile = (name: string) => page.getByRole("group", { name });
  await expect(tile("Requests")).toContainText("4");
  await expect(tile("Error rate")).toContainText("0%");
  await expect(tile("Fallbacks")).toContainText("1");
  await expect(page.getByRole("region", { name: "Table: By model" })).toContainText("mock-a-ok");
  await expectEverybodyCanUse(page);

  await page.getByRole("link", { name: "Request traces" }).click();
  await expect(page.getByRole("row")).toHaveCount(5);
  await page.getByLabel("Show").selectOption({ label: "Needed a second model" });
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("row")).toHaveCount(2);
  await expect(page).toHaveURL(/only=fallbacks/);
  await expectEverybodyCanUse(page);

  await page.getByRole("row").last().getByRole("link").click();
  await expect(page.getByText(saved.id)).toBeVisible();
  const attempts = page.getByRole("region", { name: "Table: Attempts" });
  await expect(attempts.getByRole("row").nth(1)).toContainText("failed on purpose, by a test");
  await expect(attempts.getByRole("row").nth(2)).toContainText("mock-b");
  await expectEverybodyCanUse(page);

  await page.goto(`/teams/${team.id}/traces/${refused.id}`);
  await expect(page.getByText("400, blocked_topic")).toBeVisible();
  await expect(page.getByText("No model was asked")).toBeVisible();

  await page.goto(`/teams/${team.id}/traces/${good.id}`);
  await expect(page.getByText("1 × phone number")).toBeVisible();
  await expect(page.getByText("Where is my order?")).toBeHidden();
  await page.getByRole("link", { name: "Read the messages" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Where is my order?" })).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: "a fixed answer from the mock" })).toBeVisible();
  await expect(page.locator("body")).not.toContainText("9876543210");

  await page.getByRole("link", { name: "all its requests" }).click();
  await expect(page.getByRole("row")).toHaveCount(2); // the head, and the one request of this conversation
});

test("who may see what of a request", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  const { good } = await makeTraffic(owner, team);
  const viewer = await makePerson(admin.api, "Ravi");
  await join(owner, team, viewer, "Viewer");

  // A Viewer sees the cost and the delay, and not what people wrote. The same for the Platform team.
  for (const person of [viewer, admin]) {
    await enter(person, `/teams/${team.id}/traces/${good.id}?text=1`);
    await expect(page.getByText("Answered by")).toBeVisible();
    await expect(page.getByText("Only members of this team whose role includes")).toBeVisible();
    await expect(page.locator("body")).not.toContainText("Where is my order?");
  }

  // Another team does not even learn that this request exists.
  const other = await makeTeam(admin.api, "Search");
  await enter(other.owner, `/teams/${other.team.id}/traces/${good.id}`);
  await expect(page.getByText("There is no such page")).toBeVisible();
});

test("the numbers of a chart can be read with a mouse, with the arrow keys and in a table", async ({
  page,
  admin,
  enter,
}) => {
  await enter(admin, "/");
  const chart = page.getByRole("slider", { name: "Requests, moment by moment", exact: true });
  await chart.hover({ position: { x: 5, y: 20 } });
  await expect(chart.getByText("requests")).toBeVisible();
  await chart.press("End");
  const last = await chart.getAttribute("aria-valuetext");
  await chart.press("ArrowLeft");
  expect(await chart.getAttribute("aria-valuetext")).not.toBe(last);
  await chart.press("Escape");
  await expect(chart.getByText("requests")).toBeHidden();

  const requests = page.getByRole("region", { name: "Requests", exact: true });
  await requests.getByText("Show as a table").click();
  await expect(requests.getByRole("row")).toHaveCount(25);
});

test("pointing at a number shows what it means", async ({ page, admin, enter }) => {
  await enter(admin, "/");
  const meaning = page.getByRole("tooltip").filter({ hasText: "A caller's own mistakes do not count." });
  await expect(meaning).toBeHidden();
  await page.getByRole("button", { name: "Error rate" }).hover();
  await expect(meaning).toBeVisible();
});
