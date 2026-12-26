import type { TestProject } from "vitest/node";
import { prepareDatabase } from "../support/database";

export default async function setup(project: TestProject) {
  const url = project.config.env.DATABASE_URL;
  if (!url) throw new Error("DATABASE_URL is not set in vitest.config.mts");
  await prepareDatabase(url);
}
