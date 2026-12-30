import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  outputDir: "results/browser",
  workers: 1,
  timeout: 240_000, // the whole journey, with a real video in the middle
  expect: { timeout: 15_000 },
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: {
    baseURL: process.env.JOURNEY_URL,
    channel: "chrome", // the Chrome on this computer. It can also play our videos.
    viewport: { width: 1280, height: 800 },
    actionTimeout: 15_000,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
});
