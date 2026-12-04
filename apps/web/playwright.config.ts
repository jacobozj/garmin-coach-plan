import { defineConfig } from "@playwright/test";
import os from "node:os";
import path from "node:path";

const repositoryRoot = path.resolve(__dirname, "../..");
const virtualenvPython = process.platform === "win32"
  ? path.join(repositoryRoot, ".venv", "Scripts", "python.exe")
  : path.join(repositoryRoot, ".venv", "bin", "python");
const python = process.env.E2E_PYTHON ?? virtualenvPython;
const database = path.join(os.tmpdir(), `garmin-coach-pwa-${process.pid}.db`).replaceAll("\\", "/");

export default defineConfig({
  testDir: "./tests",
  outputDir: "./test-results",
  reporter: "line",
  timeout: 30_000,
  // The E2E specs share one temporary SQLite database and API process.
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:3013",
    channel: "chrome",
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: `"${python}" -m apps.api.app.serve`,
      cwd: repositoryRoot,
      env: {
        DATABASE_URL: `sqlite:///${database}`,
        GARMIN_MODE: "demo",
        GARMIN_WORKOUT_WRITES_ENABLED: "false",
        PORT: "8013",
      },
      url: "http://127.0.0.1:8013/api/connection",
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command: "npm run build && npm run start -- --port 3013",
      cwd: __dirname,
      env: { API_BASE_URL: "http://127.0.0.1:8013" },
      url: "http://127.0.0.1:3013",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
