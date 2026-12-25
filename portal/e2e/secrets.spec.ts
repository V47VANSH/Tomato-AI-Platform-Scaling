import { randomInt, randomUUID } from "node:crypto";

import type { Page } from "@playwright/test";

import { readSession, SESSION_COOKIE } from "../src/session/cookie";
import { findOnDisks, readLogs } from "./kept";
import { makeAccount, makeTeam, PLATFORM, TEST_DOMAIN, TEST_SLUG } from "./platform";
import { expect, test } from "./test";
import { useThePretendProvider } from "./traffic";

const random = () => randomUUID().slice(0, 13);
const dialog = (page: Page) => page.getByRole("dialog");

test("what people type in or see once is in no log and on no disk", async ({ page, admin, enter }) => {
  const { team, owner } = await makeTeam(admin.api, "Refunds");
  useThePretendProvider(team);
  const noor = await makeAccount(admin.api, "Noor");
  const nearlyRight = `nearly ${random()}`;
  const chosen = `chosen ${random()}`;
  const credential = `sk-${random()}`;
  const phone = `98${randomInt(10 ** 7, 10 ** 8)}`;
  const customer = `priya-${random()}@example.com`;

  await page.goto("/sign-in");
  for (const password of [nearlyRight, noor.password]) {
    await page.getByLabel("Email").fill(noor.email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    if (password === nearlyRight) await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
  }
  await page.getByLabel("New password").fill(chosen);
  await page.getByLabel("The same again").fill(chosen);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("but you are in no team")).toBeVisible();
  const cookie = (await page.context().cookies()).find((one) => one.name === SESSION_COOKIE);
  const session = readSession(cookie?.value)!;

  await enter(owner, `/teams/${team.id}/keys`);
  await page.getByRole("button", { name: "New personal key" }).click();
  await dialog(page).getByLabel("Name").fill("My laptop");
  await dialog(page).getByRole("button", { name: "Create" }).click();
  const key = await dialog(page).getByTestId("secret").innerText();

  await page.goto(`/teams/${team.id}/playground`);
  const mark = random();
  await page.getByLabel("Your message").fill(`${mark}: call ${phone} or write to ${customer}`);
  await page.getByLabel("Your message").press("Enter");
  const link = page.getByRole("link", { name: "Open the request" });
  const request = (await link.getAttribute("href"))!.split("/").at(-1)!;

  await enter(admin, `/teams/${PLATFORM.id}/models`);
  await page.getByRole("button", { name: "New custom model" }).click();
  await dialog(page)
    .getByLabel("Name", { exact: true })
    .fill(TEST_SLUG + random());
  await dialog(page).getByLabel("Address").fill("http://mock-provider:8900/v1");
  await dialog(page).getByLabel("Its name on that server").fill("mock-ok");
  await dialog(page).getByLabel("Key of the server").fill(credential);
  await dialog(page).getByLabel("Longest conversation, in tokens").fill("8192");
  await dialog(page).getByLabel("₹ for a million tokens read").fill("1");
  await dialog(page).getByLabel("₹ for a million written").fill("1");
  await dialog(page).getByRole("button", { name: "Save" }).click();
  await expect(dialog(page)).toBeHidden();

  // A search that finds nothing proves nothing. So first what must be there: the question, and who has an account.
  await expect(() => expect(findOnDisks([mark, noor.email])).toHaveLength(2)).toPass({ timeout: 15_000 });
  const secrets = [nearlyRight, noor.password, chosen, credential, key, session.accessToken, session.renewWith];
  expect(findOnDisks([...secrets, phone, customer])).toEqual([]);

  const logs = readLogs();
  expect(logs).toContain(request);
  const never = [...secrets, phone, customer, mark, noor.email, `@${TEST_DOMAIN}`];
  expect(never.filter((text) => logs.includes(text))).toEqual([]);
  expect(logs).not.toMatch(/eyJ[\w-]{10}/); // how every login and every pass for the playground begins
});
