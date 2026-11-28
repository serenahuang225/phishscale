import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const api = process.env.PHISHSCALE_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  base: "/app/",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/v1": api,
      "/healthz": api
    }
  },
  build: { outDir: "dist", emptyOutDir: true }
});
