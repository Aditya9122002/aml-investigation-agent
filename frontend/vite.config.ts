import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // On your laptop, send API calls to the Python server.
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
});
