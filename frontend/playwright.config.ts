import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
const state = mkdtempSync(path.join(tmpdir(), "specflow-browser-"));
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 60000,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://localhost:3000",
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command:
        "../detection/.venv/bin/python -m uvicorn specflow_detect.api:app --app-dir ../detection --host 127.0.0.1 --port 8000",
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: false,
      env: {
        SPECFLOW_CLIENT: "mock",
        SPECFLOW_DB: path.join(state, "browser.db"),
        SPECFLOW_OUTPUT_DIR: path.join(state, "exports"),
        SPECFLOW_CALL_LOG: path.join(state, "calls.jsonl"),
      },
    },
    {
      command: "npm run start -- --hostname 127.0.0.1",
      url: "http://localhost:3000",
      reuseExistingServer: false,
      timeout: 120000,
    },
  ],
});
