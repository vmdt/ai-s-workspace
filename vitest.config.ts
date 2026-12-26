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
    include: ["tests/{unit,integration}/**/*.test.ts"],
  },
});
