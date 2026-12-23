import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const backend = `http://127.0.0.1:${process.env.STRATUM_BACKEND_PORT ?? "8000"}`;

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: process.env.STRATUM_FRONTEND_HOST ?? "localhost",
    port: Number(process.env.STRATUM_FRONTEND_PORT ?? 3000),
    strictPort: true,
    proxy: { "/api": { target: backend, changeOrigin: false } },
  },
  preview: {
    host: process.env.STRATUM_FRONTEND_HOST ?? "localhost",
    port: Number(process.env.STRATUM_FRONTEND_PORT ?? 3000),
    proxy: { "/api": { target: backend } },
  },
});
