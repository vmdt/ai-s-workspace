import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  test: {
    environment: "node",
    env: {
      DATABASE_URL: "postgres://app:app@localhost:5433/ai_study_test",
      BETTER_AUTH_SECRET: "test-only-secret-not-used-anywhere-else",
      BETTER_AUTH_URL: "http://localhost:3000",
    },
    projects: [
      {
        extends: true,
        test: { name: "unit", include: ["tests/unit/**/*.test.ts"] },
      },
      {
        extends: true,
        test: {
          name: "integration",
          include: ["tests/integration/**/*.test.ts"],
          globalSetup: "tests/integration/global-setup.ts",
          // These tests share one database.
          fileParallelism: false,
        },
      },
    ],
  },
});
