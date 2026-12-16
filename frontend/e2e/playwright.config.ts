import { defineConfig } from "@playwright/test";

export default defineConfig({
  globalSetup: "./stack.ts",
  workers: 1,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:3100", viewport: { width: 1440, height: 900 }, trace: "retain-on-failure" }
});
