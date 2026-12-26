import { defineConfig } from '@playwright/test'

const root = new URL('../..', import.meta.url).pathname

// Both real services are started for the tests: nothing is mocked.
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  use: {
    baseURL: 'http://127.0.0.1:5173',
    // Locally, use the installed Chrome (no browser download); in CI, Playwright's own Chromium.
    channel: process.env.CI ? undefined : 'chrome',
    acceptDownloads: true,
  },
  webServer: [
    {
      command: 'uv run python -m tests.fixtures.generate && uv run uvicorn --app-dir apps/api app.main:app --host 127.0.0.1 --port 8000',
      cwd: root,
      url: 'http://127.0.0.1:8000/api/health',
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: 'npm run dev',
      url: 'http://127.0.0.1:5173',
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
})
