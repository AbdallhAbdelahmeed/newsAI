import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// وقت التطوير: أي طلب /api بيتحوّل للـ FastAPI على بورت 8000
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});