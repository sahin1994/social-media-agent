import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const server = "http://127.0.0.1:8040";

export default defineConfig({
  plugins: [react()],
  build: { outDir: "../src/social_agent/ui_dist", emptyOutDir: true, assetsInlineLimit: 0 },
  // While working on the screens: "npm run dev" next to "social-agent app"
  server: { proxy: { "/api": { target: server, changeOrigin: true, headers: { origin: server } } } },
  test: { environment: "jsdom" },
});
