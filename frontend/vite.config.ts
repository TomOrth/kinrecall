import { defineConfig } from "vitest/config";
import { loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  return {
    plugins: [react()],
    server: {
      proxy: {
        "/api": env.KINRECALL_API_URL || "http://127.0.0.1:8000",
      },
    },
    test: {
      environment: "jsdom",
      // The browser suite in `e2e/` belongs to Playwright, not to vitest.
      include: ["src/**/*.test.{ts,tsx}"],
    },
  };
});
