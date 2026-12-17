import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// The API is the one running from the repo; only the page is new. Proxying
// keeps every call same-origin, so nothing here depends on the CORS rule the
// deployed app sets.
const api = { target: "http://127.0.0.1:8000", changeOrigin: true };

export default defineConfig({
  plugins: [vue()],
  // Built straight into the serving package. `api.py` resolves `static/`
  // relative to its own file, so the page ships inside the wheel and the image
  // and resolves the same way in a checkout. Writing the build anywhere else
  // would make it cwd-relative, which is how `vocab/` came to be silently
  // empty in the only deployment that holds patient data.
  base: "/static/",
  build: { outDir: "../serve/src/limitatio/static", emptyOutDir: true },
  server: {
    port: 5173,
    proxy: { "/check": api, "/qualifying": api, "/preparations": api, "/healthz": api },
  },
});
