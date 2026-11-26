import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0 }, // nada de data: URI, para a CSP ficar simples
  server: { proxy: { "/api": { target: process.env.API_URL ?? "http://localhost:3000", ws: true } } },
});
