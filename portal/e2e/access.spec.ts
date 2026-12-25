import type { Page } from "@playwright/test";

import { join, makePerson, makeTeam } from "./platform";
import { expect, expectEverybodyCanUse, test } from "./test";
import { useThePretendProvider } from "./traffic";

const dialog = (page: Page) => page.getByRole("dialog");
const row = (page: Page, name: string) => page.getByRole("row", { name });

test("a model is kept for a few, a colleague asks for it, and gets it for a week", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const ravi = await makePerson(admin.api, "Ravi");
  await join(owner, team, ravi, "Developer");

  await enter(owner, `/teams/${team.id}/models`);
  await page.getByRole("link", { name: "mock-a-ok", exact: true }).click();
  await expect(page.getByText("Everybody in this team may use it.", { exact: true })).toBeVisible();
  await page.getByLabel("In this team, only for those whom we choose").check();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("In this team, only those may use it whom somebody chose.")).toBeVisible();

  await enter(ravi, `/teams/${team.id}/access`);
  const others = page.getByRole("region", { name: "What you can ask for", exact: true });
  await others.getByRole("button", { name: "Ask for access: mock-a-ok" }).click();
  await dialog(page).getByLabel("For how long").selectOption("7 days");
  await dialog(page).getByLabel("What for").fill("Comparing answers for refunds");
  await dialog(page).getByRole("button", { name: "Ask" }).click();
  await expect(row(page, "mock-a-ok")).toContainText("you asked for it");

  await enter(owner, `/teams/${team.id}/change-requests`);
  const wish = page.getByRole("listitem").filter({ hasText: "Comparing answers for refunds" });
  await expect(wish).toContainText("The model mock-a-ok for Ravi, for 7 days");
  await wish.getByRole("button", { name: "Approve" }).click();
  await dialog(page).getByRole("button", { name: "Approve" }).click();
  await expect(wish).toContainText("Approved by Asha");

  await enter(ravi, `/teams/${team.id}/access?kind=model`);
  const mine = page.getByRole("region", { name: "What you may use", exact: true });
  await expect(mine.getByRole("row", { name: "mock-a-ok" })).toContainText("your team chose you for it");
  await expect(mine.getByRole("row", { name: "mock-a-ok" })).toContainText("until");
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`everybody can use the pages about access, ${colorScheme}`, async ({ page, admin, enter }) => {
    const { team, owner } = await makeTeam(admin.api, "Refunds");
    useThePretendProvider(team);
    await page.emulateMedia({ colorScheme });
    await enter(owner, `/teams/${team.id}/access`);
    await expectEverybodyCanUse(page);
    await page.getByRole("link", { name: "mock-a-ok", exact: true }).click();
    await expect(page.getByRole("region", { name: "Who may use it" })).toBeVisible();
    await expectEverybodyCanUse(page);
    await page.getByRole("button", { name: "Give access" }).click();
    await expectEverybodyCanUse(page);
  });
}
