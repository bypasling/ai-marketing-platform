import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests',
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: process.env.AMP_BROWSER_URL,
    locale: 'zh-CN',
    timezoneId: 'America/Los_Angeles',
    viewport: { width: 1440, height: 960 },
    launchOptions: { executablePath: process.env.AMP_CHROME || undefined },
  },
})
