import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  outputDir: "../results",
  // No retries: the app and its fakes are repeatable, so a test that fails once is a real problem.
  retries: 0,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: "list",
  use: {
    // Fixed on purpose: this name exists only inside docker-compose.e2e.yml.
    baseURL: "http://frontend:3000",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
});
