import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    // Data access goes through src/server, which always filters by user.
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/server/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: [
                "@/server/db",
                "@/server/db/*",
                "**/server/db",
                "**/server/db/*",
                "pg",
                "drizzle-orm",
                "drizzle-orm/*",
              ],
              message: "Use a function from src/server instead.",
            },
          ],
        },
      ],
    },
  },
  globalIgnores([
    ".next/**",
    "next-env.d.ts",
    "test-results/**",
    "playwright-report/**",
    // Agent tooling and scratch files, not project code
    ".claude/**",
    ".superpowers/**",
  ]),
]);

export default eslintConfig;
