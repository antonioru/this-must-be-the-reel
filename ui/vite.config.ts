import { defineConfig } from "vitest/config";
import { mock } from "./mock.ts";

const server = `http://127.0.0.1:${process.env.REEL_UI_PORT || 8765}`;

export default defineConfig(({ mode }) => ({
  plugins: mode === "mock" ? [mock()] : [],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    // the server answers its own page only: the Host and the Origin it sees are its own
    proxy: mode === "mock" ? {} : { "/api": { target: server, changeOrigin: true, headers: { Origin: server } } },
  },
  build: {
    outDir: "../server/dist",
    emptyOutDir: true,
    assetsInlineLimit: 0, // the worklets stay files
    chunkSizeWarningLimit: 1000, // kB. The page comes from this computer: its size does not matter
    rolldownOptions: { checks: { moduleLevelDirective: false } }, // the "use client" of each file of Mantine: for a server that draws the page, and there is none
  },
  test: { environment: "node", css: true }, // css: look.test.ts reads the stylesheet, which is left empty without it
}));
