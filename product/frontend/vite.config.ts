/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// La Mini App se sirve desde FastAPI en /app (mismo origen que /api/v1).
// En desarrollo, `npm run dev` reenvía /api al backend local.
export default defineConfig({
  base: "/app/",
  plugins: [react()],
  server: {
    proxy: { "/api": "http://localhost:8000" },
  },
  test: {
    environment: "node",
  },
});
