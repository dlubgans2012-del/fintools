import { defineConfig } from '@playwright/test';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const baseURL = 'http://127.0.0.1:4174';
const dataDir = mkdtempSync(join(tmpdir(), 'capital-atlas-e2e-'));
process.on('exit', () => rmSync(dataDir, { force: true, recursive: true, maxRetries: 3 }));

export default defineConfig({
  testDir: '../tests',
  testMatch: '**/*.spec.mts',
  workers: 1,
  reporter: 'list',
  forbidOnly: Boolean(process.env.CI),
  use: {
    browserName: 'chromium',
    baseURL,
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH },
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'python -m uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 4174 --no-access-log',
    cwd: root,
    env: { CAPITAL_ATLAS_DATA_DIR: dataDir },
    url: `${baseURL}/api/v1/health`,
    reuseExistingServer: false,
    timeout: 20_000,
  },
});
