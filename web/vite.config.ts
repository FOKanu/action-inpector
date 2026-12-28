import { defineConfig } from "vite";

export default defineConfig({
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    open: false,
    proxy: {
      "/traces": "http://127.0.0.1:8090",
      "/runs": "http://127.0.0.1:8090",
      "/health": "http://127.0.0.1:8090",
      "/ingest": "http://127.0.0.1:8090",
    },
  },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    strictPort: true,
    open: false,
  },
});
