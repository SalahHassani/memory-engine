import { defineConfig, devices } from '@playwright/test'

// Browser smoke tests against the real backend on a throwaway data folder (Phase 6 step 0).
export default defineConfig({
  testDir: './e2e',
  workers: 1, // one shared account per run; tests build on each other
  retries: 0,
  reporter: process.env.CI ? 'github' : 'list',
  use: { baseURL: 'http://127.0.0.1:8799', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: './e2e/server.sh',
    url: 'http://127.0.0.1:8799/api/auth/status',
    timeout: 60_000,
    reuseExistingServer: false,
  },
})
