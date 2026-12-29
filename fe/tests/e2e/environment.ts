/** The address of the frontend under test, and what its backend needs. */
export const baseURL = "http://localhost:3100";

export const backendEnv = {
  DATABASE_URL: "postgres://app:app@localhost:5433/ai_study_e2e",
  APP_URL: baseURL,
  ENRICHMENT_ENABLED: "true",
};
