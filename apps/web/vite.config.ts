import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api\b/, ""),
      },
    },
  },
  // VITE_API_BASE_URL is consumed at build time via import.meta.env.VITE_API_BASE_URL.
  // Set it in .env.local or at runtime; the api client defaults to http://localhost:8000.
});
