// Renders Graphviz sources to SVG and vector PDF without a system Graphviz.
//
//   cd docs/diagrams && npm install && node render.mjs [file.dot ...]
//
// With no arguments it renders every file in src/report/ (the figures used in the report)
// to rendered/report/<name>.svg and rendered/report/<name>.pdf.
// Layout: @viz-js/viz (Graphviz compiled to WebAssembly).
// PDF: headless Chromium through playwright-core, so text stays vector and sharp in print.
// For every file it prints the SVG width in points and the smallest font size, so the
// printed size is: smallest font x (printed width in pt / SVG width in pt).
import { instance } from "@viz-js/viz";
import { chromium } from "playwright-core";
import { readFileSync, writeFileSync, readdirSync, mkdirSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const files = args.length
  ? args
  : readdirSync(join(here, "src", "report"))
      .filter((f) => f.endsWith(".dot"))
      .map((f) => join(here, "src", "report", f));
const outDir = join(here, "rendered", "report");
mkdirSync(outDir, { recursive: true });

const viz = await instance();
const browser = await chromium.launch();
const page = await browser.newPage();
for (const file of files) {
  const name = basename(file, ".dot");
  const svg = viz.renderString(readFileSync(file, "utf8"), { format: "svg", engine: "dot" });
  writeFileSync(join(outDir, `${name}.svg`), svg);
  const m = svg.match(/<svg width="([\d.]+)pt" height="([\d.]+)pt"/);
  const w = Number(m[1]);
  const h = Number(m[2]);
  const sizes = [...svg.matchAll(/font-size="([\d.]+)"/g)].map((x) => Number(x[1]));
  await page.setContent(
    `<!doctype html><html><head><style>@page{margin:0}html,body{margin:0;padding:0}svg{display:block}</style></head><body>${svg.replace(/^[\s\S]*?(<svg)/, "$1")}</body></html>`,
  );
  await page.pdf({
    path: join(outDir, `${name}.pdf`),
    width: `${(w + 1) / 72}in`,
    height: `${(h + 1) / 72}in`,
    printBackground: true,
    pageRanges: "1",
  });
  console.log(`${name}: ${w} x ${h} pt, smallest font ${Math.min(...sizes)} pt`);
}
await browser.close();
