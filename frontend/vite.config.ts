/// <reference types="vitest" />
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// In dev, /api calls are proxied to the FastAPI backend (no CORS issues).
// 127.0.0.1 is used on purpose: on Windows "localhost" can resolve to IPv6 and hit the wrong server.
export default defineConfig({
  plugins: [react()],
  test: { environment: "jsdom", globals: false, css: false },
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } },
  },
});
