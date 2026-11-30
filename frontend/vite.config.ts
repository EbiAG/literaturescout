import path from "node:path";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

// Dev: Vite serves the app on 5173 and proxies /api and /attachments to the
// FastAPI backend on 14242. Prod: `vite build` emits dist/, which FastAPI serves.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": path.resolve(__dirname, "./src") },
  },
  server: {
    port: 5173,
    strictPort: true,
    fs: { allow: [path.resolve(__dirname, "..")] }, // docs/help.md is imported by the Help page
    proxy: {
      "/api": "http://127.0.0.1:14242",
      "/attachments": "http://127.0.0.1:14242",
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
