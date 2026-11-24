import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests run against the real stack (backend + PostgreSQL + Vite dev server).
 * Start both first (see README "Run the tests"), then: npx playwright test
 */
export default defineConfig({
  testDir: "./e2e",
  outputDir: "./test-results",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { outputFolder: "playwright-report", open: "never" }]],
  use: {
    baseURL: process.env.PEOPLEOS_E2E_URL ?? "http://localhost:5173",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
  },
});
