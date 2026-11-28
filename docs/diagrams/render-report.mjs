// Renders the report versions of the diagrams to vector PDF (and SVG) in docs/diagrams/rendered/report/.
// The full diagrams (src/*.dot -> rendered/*.svg, *.png) stay as they are; see render.mjs.
//
// Why: printed at A4 text width, the full diagrams had 2 to 5 pt text. The report needs >= 6 pt (7 pt preferred).
// How: each job below starts from a source file and applies only presentation changes:
//   - drops the in-image title (the report caption carries it),
//   - maps font sizes up (fonts),
//   - optionally keeps only the name row of each table (namesOnly), for the data model figures,
//   - optionally tightens spacing.
// Nodes and edges are never added or removed here. Where a figure needed hand layout (line breaks, fewer
// repeated labels), the job reads a hand-edited copy in src/report/ that names its source file at the top.
//
// Tooling lives outside the repo, as for render.mjs:
//   npm init -y && npm i @viz-js/viz playwright-core      (in any folder)
//   DIAGRAM_TOOLS=/path/to/that/folder node docs/diagrams/render-report.mjs [job ...]
// For every job it prints the SVG size and the smallest font. Printed size of a font =
// font size x (printed width in pt / SVG width in pt).
import { createRequire } from "node:module";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const tools = process.env.DIAGRAM_TOOLS;
if (!tools) throw new Error("Set DIAGRAM_TOOLS to the folder holding node_modules/@viz-js/viz and playwright-core");
const req = createRequire(join(resolve(tools), "package.json"));
const { instance } = await import(pathToFileURL(req.resolve("@viz-js/viz")).href);
const { chromium } = req("playwright-core");

const ERD_FONTS = { 11: 15, 10: 15, 9: 15, 8: 14 };
const VIEW_FONTS = { 11: 15, 10: 15, 9: 14 };
const JOBS = {
  "erd-module1": {
    src: "src/erd-module1.dot", fonts: ERD_FONTS, namesOnly: true, nodesep: 0.12, ranksep: 0.3,
    stack: [["hr_bank_account", "hr_department"], ["hr_document", "hr_timesheet"]],
  },
  "erd-module2": {
    src: "src/erd-module2.dot", fonts: ERD_FONTS, namesOnly: true, nodesep: 0.06, ranksep: 0.2,
    // key tables of each sub-module; the full overview is rendered/erd-module2.svg
    keepPrefix: "ta_",
    keep: [
      "ta_requisition", "ta_candidate", "ta_application", "ta_interview", "ta_hire_decision",
      "ta_checklist_template", "ta_lifecycle_case", "ta_lifecycle_task", "ta_access_grant",
      "ta_review_cycle", "ta_goal", "ta_review", "ta_feedback_request",
      "ta_skill", "ta_course", "ta_employee_skill", "ta_certification_type", "ta_employee_certification",
      "ta_career_path", "ta_career_step", "ta_succession_plan", "ta_successor",
    ],
  },
  "erd-module3": { src: "src/erd-module3.dot", fonts: ERD_FONTS, namesOnly: true, nodesep: 0.12, ranksep: 0.3 },
  "erd-module4": { src: "src/erd-module4.dot", fonts: ERD_FONTS, namesOnly: true, nodesep: 0.05, ranksep: 0.3 },
  "module-uses": { src: "src/report/module-uses.dot" },
  "cc-full": { src: "src/report/cc-full.dot" },
  "cc-prototype": { src: "src/report/cc-prototype.dot" },
  "deployment-prototype": { src: "src/report/deployment-prototype.dot" },
  install: { src: "src/report/install.dot" },
};

function derive(text, job) {
  let t = text;
  // in-image title: graph [... label=<...>]; the caption carries it
  t = t.replace(/,\s*label=<<B>[\s\S]*?\/>>\];/, "];");
  if (job.fonts) {
    t = t.replace(/fontsize=(\d+)/g, (m, n) => `fontsize=${job.fonts[n] ?? n}`);
  }
  if (job.namesOnly) {
    // keep the first row (the table name) of every HTML table
    t = t.replace(/(<TABLE[^>]*>)(<TR><TD>[\s\S]*?<\/TD><\/TR>)[\s\S]*?(<\/TABLE>)/g, "$1$2$3");
    t = t.replace(/CELLPADDING="3"/g, 'CELLPADDING="2"');
  }
  if (job.keep) {
    // key tables only: drop the other table nodes and every edge that touches them
    const dropped = new Set();
    const lines = t.split("\n").filter((line) => {
      const node = line.match(/^\s*(\w+) \[label=<<TABLE/);
      if (node && node[1].startsWith(job.keepPrefix) && !job.keep.includes(node[1])) {
        dropped.add(node[1]);
        return false;
      }
      return true;
    });
    t = lines
      .filter((line) => {
        const edge = line.match(/^\s*(\w+) -> (\w+)/);
        return !(edge && (dropped.has(edge[1]) || dropped.has(edge[2])));
      })
      .join("\n");
    console.log(`${job.src}: kept ${job.keep.length} tables, dropped ${dropped.size}`);
  }
  if (job.rankdir) t = t.replace(/rankdir=\w+/, `rankdir=${job.rankdir}`);
  // layout-only hints: invisible edges that stack clusters; they draw nothing
  if (job.stack) t = t.replace(/\}\s*$/, `${job.stack.map(([a, b]) => `  ${a} -> ${b} [style=invis];`).join("\n")}\n}\n`);
  if (job.nodesep) t = t.replace(/nodesep=[\d.]+/, `nodesep=${job.nodesep}`);
  if (job.ranksep) t = t.replace(/ranksep=[\d.]+/, `ranksep=${job.ranksep}`);
  t = t.replace(/graph \[/, "graph [pad=0.02, ");
  return t;
}

const candidates = [
  process.env.BROWSER_PATH,
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
].filter(Boolean);
const executablePath = candidates.find((p) => existsSync(p));
if (!executablePath) throw new Error("No Edge/Chrome found; set BROWSER_PATH");

const out = join(here, "rendered", "report");
mkdirSync(out, { recursive: true });
const names = process.argv.length > 2 ? process.argv.slice(2) : Object.keys(JOBS);
const viz = await instance();
const browser = await chromium.launch({ executablePath });
const page = await browser.newPage();
for (const name of names) {
  const job = JOBS[name];
  if (!job) throw new Error(`Unknown job ${name}`);
  const dot = derive(readFileSync(join(here, job.src), "utf8"), job);
  const svg = viz.renderString(dot, { format: "svg", engine: "dot" });
  writeFileSync(join(out, `${name}.svg`), svg);
  const m = svg.match(/<svg width="([\d.]+)pt" height="([\d.]+)pt"/);
  const w = Number(m[1]);
  const h = Number(m[2]);
  const sizes = [...svg.matchAll(/font-size="([\d.]+)"/g)].map((x) => Number(x[1]));
  await page.setContent(
    `<!doctype html><html><head><style>@page{margin:0}html,body{margin:0;padding:0;background:#fff}svg{display:block}</style></head><body>${svg.replace(/^[\s\S]*?(<svg)/, "$1")}</body></html>`,
  );
  await page.pdf({ path: join(out, `${name}.pdf`), width: `${(w + 1) / 72}in`, height: `${(h + 1) / 72}in`, printBackground: true, pageRanges: "1" });
  console.log(`${name}: ${w} x ${h} pt, smallest font ${Math.min(...sizes)} pt`);
}
await browser.close();
