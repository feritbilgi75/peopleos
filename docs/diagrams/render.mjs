// Renders docs/diagrams/src/*.dot to docs/diagrams/rendered/*.svg and *.png.
// No Graphviz binary needed: uses the WASM build (@viz-js/viz) and a local
// Chromium/Edge through playwright-core for SVG -> PNG (150 dpi, same as `dot -Tpng -Gdpi=150`).
//
// Tooling lives OUTSIDE the repo. One-time setup in any temp folder:
//   npm init -y && npm i @viz-js/viz playwright-core
// Run (Node 18+), pointing DIAGRAM_TOOLS at that folder:
//   DIAGRAM_TOOLS=/path/to/tmp node docs/diagrams/render.mjs [name ...]
// Optional: BROWSER_PATH=/path/to/msedge-or-chrome (default: Edge, then Chrome on Windows).
// Without names, every src/*.dot is rendered.
import { createRequire } from "node:module";
import { readFileSync, writeFileSync, readdirSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const tools = process.env.DIAGRAM_TOOLS;
if (!tools) throw new Error("Set DIAGRAM_TOOLS to the folder holding node_modules/@viz-js/viz and playwright-core");
const req = createRequire(join(resolve(tools), "package.json"));
const { instance } = await import(pathToFileURL(req.resolve("@viz-js/viz")).href);
const { chromium } = req("playwright-core");

const candidates = [
  process.env.BROWSER_PATH,
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
].filter(Boolean);
const executablePath = candidates.find((p) => existsSync(p));
if (!executablePath) throw new Error("No Edge/Chrome found; set BROWSER_PATH");

const src = join(here, "src");
const out = join(here, "rendered");
mkdirSync(out, { recursive: true });
const names =
  process.argv.length > 2
    ? process.argv.slice(2)
    : readdirSync(src)
        .filter((f) => f.endsWith(".dot"))
        .map((f) => f.replace(/\.dot$/, ""));

const viz = await instance();
const browser = await chromium.launch({ executablePath });
const DPI = 150;
for (const name of names) {
  const svg = viz.renderString(readFileSync(join(src, `${name}.dot`), "utf8"), { format: "svg" });
  writeFileSync(join(out, `${name}.svg`), svg);
  const m = svg.match(/<svg width="([\d.]+)pt" height="([\d.]+)pt"/);
  const w = Math.ceil((parseFloat(m[1]) * 96) / 72);
  const h = Math.ceil((parseFloat(m[2]) * 96) / 72);
  const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: DPI / 96 });
  await page.setContent(
    `<html><body style="margin:0;background:#fff">${svg.replace(/^[\s\S]*?<svg/, "<svg")}</body></html>`,
  );
  await page.screenshot({ path: join(out, `${name}.png`), clip: { x: 0, y: 0, width: w, height: h } });
  await page.close();
  console.log(name, `${w}x${h}px css`);
}
await browser.close();
