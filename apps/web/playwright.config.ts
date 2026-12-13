import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  retries: 0,
  workers: 1,
  reporter: [["list"], ["json", { outputFile: ".logs/pw-report.json" }]],
  outputDir: ".logs/pw-results",
  use: {
    baseURL: process.env.BASE_URL || "http://localhost:3000",
    acceptDownloads: true,
    viewport: { width: 1440, height: 900 },
    launchOptions: { args: ["--autoplay-policy=no-user-gesture-required"] },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
});
