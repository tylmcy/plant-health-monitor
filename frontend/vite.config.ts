import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig({
  plugins: [vue()],
  base: "/static/app/",
  build: { manifest: "manifest.json", rollupOptions: {input: ["index.html", "src/adminHeader.ts"]}, chunkSizeWarningLimit: 900 },
});
