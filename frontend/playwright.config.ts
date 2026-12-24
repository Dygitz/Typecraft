import { defineConfig } from '@playwright/test'

const baseURL = 'http://127.0.0.1:5189'
export default defineConfig({
  testDir: './tests',
  timeout: 180_000,
  expect: { timeout: 40_000 },
  use: {
    baseURL,
    launchOptions: { executablePath: process.env.TYPECRAFT_CHROMIUM || undefined },
  },
  webServer: {
    command: 'npm run dev -- --port 5189 --strictPort',
    url: baseURL,
    reuseExistingServer: false,
  },
})
