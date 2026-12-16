import { defineConfig, devices } from "@playwright/test";

/**
 * The end-to-end run, against the real API and a seeded SQLite file.
 *
 * The backend owns every decision, so this suite starts one, seeds the demo
 * fixtures into a throwaway database, and drives the browser the way a
 * counselor would. Each run begins from a fresh file, so a decision recorded
 * by an earlier run cannot make a later one pass.
 */
const API_PORT = 8077;
const WEB_PORT = 5317;
const DATABASE = "/tmp/kinrecall-e2e.db";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: [
        `cd ../backend`,
        `rm -f ${DATABASE}`,
        `KINRECALL_DATABASE_PATH=${DATABASE} uv run python -m app.storage.seed`,
        `KINRECALL_DATABASE_PATH=${DATABASE} uv run uvicorn app.main:app --port ${API_PORT}`,
      ].join(" && "),
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `KINRECALL_API_URL=http://127.0.0.1:${API_PORT} pnpm dev --port ${WEB_PORT} --strictPort`,
      url: `http://localhost:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
