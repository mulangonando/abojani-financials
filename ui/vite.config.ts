import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev server proxies /api -> Flask (http://127.0.0.1:8000) so the browser sees a
// single origin in development. The API key (if the backend requires one) is sent
// by the client from VITE_API_KEY. CORS on the backend covers non-proxied use.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ""),
      },
    },
  },
});
