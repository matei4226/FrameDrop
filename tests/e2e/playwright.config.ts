import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: ["final.spec.ts", "upload.spec.ts"],
  timeout: 240_000,
  workers: 1,
  reporter: [["list"]],
  outputDir: "../../storage/qa/tmp/final/pw-out",
  use: { baseURL: process.env.QA_BASE || "https://framedrop.online", viewport: { width: 1440, height: 900 }, acceptDownloads: true },
});
