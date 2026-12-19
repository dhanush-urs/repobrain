import { defineConfig, devices } from "@playwright/test";

/**
 * Playwright configuration for RepoBrain E2E tests.
 *
 * Tests run against the locally running dev/prod server.
 * Set BASE_URL env var to override (e.g. for CI against a staging deployment).
 *
 * For live indexing smoke checks use scripts/smoke_e2e.py from the repository root.
 *
 * Run all E2E tests:
 *   npm run test:e2e
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false, // indexing tests are stateful — run sequentially
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1, // one worker — tests share a live backend
  reporter: [
    ["list"],
    ["html", { outputFolder: "playwright-report", open: "never" }],
  ],
  use: {
    baseURL: process.env.BASE_URL || "http://localhost:3000",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
    // All requests bypass browser cache — mirrors the cache:no-store headers
    // used in OverviewContent polling and server-side page fetches
    extraHTTPHeaders: {
      "Cache-Control": "no-cache, no-store, must-revalidate",
    },
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  // Timeout for individual tests — indexing can take up to 3 minutes
  timeout: 180_000,
  expect: {
    timeout: 10_000,
  },
});
