import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

// Smoke test of the main user path against a real backend (APP_MODE=demo, no keys) and a production
// frontend build. Ports are overridable so it never collides with a dev server on 3000/8000.
const API_PORT = process.env.E2E_API_PORT ?? "8100";
const WEB_PORT = process.env.E2E_WEB_PORT ?? "3100";
const PYTHON = process.env.E2E_PYTHON ?? "python";
const root = path.resolve(__dirname, "..");
const api = `http://127.0.0.1:${API_PORT}`;
const web = `http://127.0.0.1:${WEB_PORT}`;

export default defineConfig({
  testDir: "./tests",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: web,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `${PYTHON} -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port ${API_PORT}`,
      cwd: root,
      url: `${api}/api/health`,
      env: { APP_MODE: "demo", CORS_ORIGINS: web, DATABASE_URL: "sqlite:///data/e2e.db" },
      reuseExistingServer: false,
      timeout: 60_000,
      stdout: "pipe",
      stderr: "pipe",
    },
    {
      // NEXT_PUBLIC_* is baked in at build time, so the build must see the e2e backend URL.
      command: `pnpm build && pnpm start --hostname 127.0.0.1 --port ${WEB_PORT}`,
      cwd: path.join(root, "frontend"),
      url: web,
      env: { NEXT_PUBLIC_API_URL: api },
      reuseExistingServer: false,
      timeout: 400_000,
      stdout: "pipe",
      stderr: "pipe",
    },
  ],
});
