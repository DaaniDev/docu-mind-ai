/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  // In development the UI calls /api on its own origin and Vite forwards it to FastAPI,
  // so no CORS setup is needed. Production builds use VITE_API_BASE_URL instead.
  // 127.0.0.1 rather than localhost: Node can resolve localhost to IPv6 (::1) while uvicorn
  // listens on IPv4 only, which makes every proxied request fail with a 502.
  const proxyTarget = env.DEV_API_PROXY || "http://127.0.0.1:8000";
  const proxy = { "/api": { target: proxyTarget, changeOrigin: true } };

  return {
    plugins: [react(), tailwindcss()],
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/test/setup.ts"],
      css: false,
    },
  };
});
