import { defineConfig, devices } from "@playwright/test";

const BACKEND = Number(process.env.E2E_BACKEND_PORT ?? 8010);
const FRONTEND = Number(process.env.E2E_FRONTEND_PORT ?? 3010);

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${FRONTEND}`, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1500, height: 950 } } }],
  webServer: [
    { command: "../scripts/e2e_backend.sh", url: `http://127.0.0.1:${BACKEND}/api/v1/health`, timeout: 180_000, reuseExistingServer: false,
      env: { E2E_BACKEND_PORT: String(BACKEND) }, stdout: "ignore", stderr: "ignore" },
    { command: `npx vite --host 127.0.0.1 --port ${FRONTEND} --strictPort`, url: `http://127.0.0.1:${FRONTEND}`, timeout: 60_000, reuseExistingServer: false,
      env: { STRATUM_BACKEND_PORT: String(BACKEND), STRATUM_FRONTEND_PORT: String(FRONTEND) } },
  ],
});
