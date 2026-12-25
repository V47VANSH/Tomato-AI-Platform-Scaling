import { defineConfig, devices } from "@playwright/test";

/** Tests in a real browser, against the whole platform with the pretend login service. See README.md. */
export default defineConfig({
  testDir: "e2e",
  globalSetup: "./e2e/prepare.ts",
  fullyParallel: true, // every test makes its own team and people, so none disturbs another
  workers: process.env.CI ? 2 : 6,
  forbidOnly: !!process.env.CI,
  timeout: process.env.CI ? 90_000 : 30_000, // the computers of GitHub are slower, and the longest test has 60 steps
  retries: 0, // a test that passes only sometimes has found something
  reporter: "list",
  use: {
    baseURL: process.env.CONSOLE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [{ name: "Chromium", use: devices["Desktop Chrome"] }],
});
