import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const BACKEND = process.env.VITE_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/price": BACKEND,
      "/yield": BACKEND,
      "/schedule": BACKEND,
      "/risk": BACKEND,
      "/elasticity": BACKEND,
      "/health": BACKEND,
      "/samples": BACKEND,
      "/benchmark": BACKEND,
      "/invariants": BACKEND,
    },
  },
  build: {
    chunkSizeWarningLimit: 800,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
