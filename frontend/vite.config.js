import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// The API is the one running from the repo; only the page is new. Proxying
// keeps every call same-origin, so nothing here depends on the CORS rule the
// deployed app sets.
const api = { target: "http://127.0.0.1:8000", changeOrigin: true };

export default defineConfig({
  plugins: [vue()],
  // Built to `dist/`, which the nginx image copies to the document root. The
  // page used to be written into the serving package so it shipped inside that
  // wheel; it is its own image now, so it is served from `/` rather than from
  // `/static/`.
  build: { outDir: "dist", emptyOutDir: true },
  server: {
    port: 5173,
    proxy: { "/check": api, "/qualifying": api, "/preparations": api, "/healthz": api },
  },
});
