import { defineConfig, devices } from "@playwright/test";

const port = 3100;
const env = {
  DATABASE_URL: "postgres://app:app@localhost:5433/ai_study_e2e",
  BETTER_AUTH_SECRET: "e2e-only-secret-not-used-anywhere-else",
  BETTER_AUTH_URL: `http://localhost:${port}`,
};

// The fixtures use the server code directly, so they need the same settings.
Object.assign(process.env, env);

export default defineConfig({
  testDir: "tests/e2e",
  globalSetup: "./tests/e2e/global-setup.ts",
  fullyParallel: true,
  workers: 3,
  timeout: 10_000,
  use: {
    baseURL: env.BETTER_AUTH_URL,
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: devices["Desktop Chrome"],
      testIgnore: "outage.spec.ts",
    },
    {
      // Breaks the shared database for a moment, so it runs after the rest.
      name: "outage",
      use: devices["Desktop Chrome"],
      testMatch: "outage.spec.ts",
      dependencies: ["chromium"],
    },
  ],
  webServer: {
    command: `npm run build && npm run start -- -p ${port}`,
    // Wait for the port, not a page: a broken page should fail its own test.
    port,
    env,
    timeout: 60_000,
  },
});
