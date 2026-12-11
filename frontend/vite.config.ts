/// <reference types="vitest/config" />
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const API = process.env.PEOPLEOS_API_URL ?? "http://127.0.0.1:8000";

/**
 * Stamps public/sw.js with this build's id (a hash of the emitted file names, which carry content
 * hashes, and of the worker's own source). A new build therefore changes the worker's bytes:
 * the browser installs it, the page offers "Update available", and the old cache is deleted.
 */
function stampServiceWorker(): Plugin {
  let outDir = "dist";
  return {
    name: "peopleos-stamp-service-worker",
    apply: "build",
    configResolved(config) {
      outDir = resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      const file = join(outDir, "sw.js");
      if (!existsSync(file)) return;
      const source = readFileSync(file, "utf8");
      const assets = existsSync(join(outDir, "assets")) ? readdirSync(join(outDir, "assets")).sort() : [];
      const id = createHash("sha256").update(source).update(assets.join("\n")).digest("hex").slice(0, 12);
      writeFileSync(file, source.replace("__BUILD_ID__", id));
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), stampServiceWorker()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    port: 5173,
    strictPort: true,
    // Same-origin proxy: the SPA and API share an origin, so cookies stay
    // SameSite=Strict and CORS stays closed (ADR-008).
    proxy: { "/api": API, "/health": API },
  },
  preview: { port: 4173, proxy: { "/api": API, "/health": API } },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
