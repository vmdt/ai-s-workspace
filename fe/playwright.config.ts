import { defineConfig, devices } from "@playwright/test";
import { backendEnv, baseURL } from "./tests/e2e/environment";

export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: true,
  workers: 3,
  timeout: 10_000,
  use: {
    baseURL,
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
  // Started one at a time, in this order. A server already running is an error.
  webServer: [
    {
      // `serve` runs the API and a worker with stand-ins for the AI services.
      command:
        "uv run python -m tests.support.e2e prepare && uv run python -m tests.support.e2e serve --port 8100",
      cwd: "../be",
      url: "http://127.0.0.1:8100/api/health",
      env: backendEnv,
      timeout: 60_000,
    },
    {
      command: "npm run build && npm run start -- -p 3100",
      // Wait for the port, not a page: a broken page should fail its own test.
      port: 3100,
      env: { API_URL: "http://127.0.0.1:8100" },
      timeout: 60_000,
    },
    {
      // A frontend without a backend, as nothing listens on port 8199. It
      // serves the build of the entry above.
      command: "npm run start -- -p 3101",
      port: 3101,
      env: { API_URL: "http://127.0.0.1:8199" },
    },
  ],
});
