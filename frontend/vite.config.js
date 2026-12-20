import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// The API is the one running from the repo; only the page is new. Proxying
// keeps every call same-origin, so nothing here depends on the CORS rule the
// deployed app sets.
//
// `API_ORIGIN=https://api.limitatio.ch npm run dev` points the proxy at the
// deployed API instead, for working on the page against the real corpus: a
// local API on an empty database answers every call with nothing, which on the
// page is indistinguishable from the API being down. The default stays local
// so nobody's dev server talks to production without saying so.
const api = { target: process.env.API_ORIGIN || "http://127.0.0.1:8000", changeOrigin: true };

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
