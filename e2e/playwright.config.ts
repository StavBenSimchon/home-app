import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./browser",
  outputDir: "/tmp/test-results",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45_000,
  reporter: "line",
  use: {
    baseURL: process.env.APP_BASE_URL ?? "http://127.0.0.1:8080",
    headless: true,
    viewport: { width: 1280, height: 900 },
  },
  expect: { timeout: 10_000 },
});
