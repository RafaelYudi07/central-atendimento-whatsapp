import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  workers: 1, // os testes dividem a mesma fila
  timeout: 45_000,
  forbidOnly: !!process.env.CI,
  use: {
    baseURL: process.env.URL_BASE ?? "http://localhost:3100",
    channel: process.env.CI ? undefined : "chrome",
    locale: "pt-BR",
    screenshot: "only-on-failure",
  },
});
