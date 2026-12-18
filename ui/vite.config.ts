/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Data: by default the dashboard reads the static export in public/data (no backend, D66).
// VITE_API_URL switches it to a live API: a URL, or "/" for the API on the same origin, which
// `make dev` reaches through the proxy below and `make demo` serves itself.
const apiTarget = process.env.HEATSHIFT_API_URL ?? "http://127.0.0.1:8000";

// Where the site is served from: "/" locally, "/heatshift/" on GitHub Pages (project site).
const base = process.env.HEATSHIFT_BASE_PATH ?? "/";

export default defineConfig({
  base,
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  build: {
    rolldownOptions: {
      output: {
        // Libraries change less often than the app: separate chunks cache across releases.
        codeSplitting: {
          groups: [
            {
              name: "charts",
              test: /node_modules[\\/](recharts|d3-|victory-vendor|@reduxjs|immer|reselect|decimal\.js)/,
            },
            {
              name: "react",
              test: /node_modules[\\/](react|react-dom|scheduler|@radix-ui|@tanstack)[\\/]/,
            },
          ],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
