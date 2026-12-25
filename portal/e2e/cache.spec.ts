import { join, makePerson, makeTeam } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { ask, makeKey, useThePretendProvider } from "./traffic";

test("a team switches its cache on, and the next one who asks gets the same answer", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Support");
  useThePretendProvider(team);
  const key = await makeKey(owner, team);
  const vera = await makePerson(admin.api, "Vera");
  await join(owner, team, vera, "Viewer");
  const question = { question: "Which cities do you deliver to?" };
  await ask(key, question);
  await page.waitForTimeout(500);
  expect((await ask(key, question)).cache).toBe("bypass"); // it is off until somebody wants it

  await enter(owner, `/teams/${team.id}/cache`);
  await page.getByLabel("Use the cache").check();
  await page.getByLabel("An answer is used for").selectOption("1 day");
  await expectEverybodyCanUse(page);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(async () => {
    expect((await ask(key, question)).cache).toBe("hit");
  }).toPass({ timeout: 15_000 });
  await expect(async () => {
    await page.reload();
    await expect(page.getByText("Answers that are kept now").locator("..")).toContainText("1", { timeout: 500 });
    await expect(page.getByText("only more polite").locator("..")).toContainText("1", { timeout: 500 });
  }).toPass({ timeout: 15_000 });
  await expect(page.getByLabel("Use the cache")).toBeChecked();
  if (process.env.PICTURES) await page.screenshot({ path: `${process.env.PICTURES}/cache.png`, fullPage: true });

  await page.getByRole("button", { name: "Empty the cache" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Empty it" }).click();
  await expect(page.getByText("Answers that are kept now").locator("..")).toContainText("0");
  expect((await ask(key, question)).cache).toBe("miss");

  await enter(vera, `/teams/${team.id}/cache`);
  await expect(page.getByLabel("Use the cache")).toBeDisabled();
  await expect(page.getByRole("button", { name: "Empty the cache" })).toHaveCount(0);
});
