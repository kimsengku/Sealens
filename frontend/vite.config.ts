import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// docker 안에서는 API_TARGET=http://backend:8000, 로컬에서는 localhost
const apiTarget = process.env.API_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    watch: process.env.VITE_POLL ? { usePolling: true, interval: 300 } : undefined,
    proxy: { "/api": { target: apiTarget, ws: true, rewrite: (p) => p.replace(/^\/api/, "") } },
  },
});
