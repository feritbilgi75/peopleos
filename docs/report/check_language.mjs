// Language check for the report text in docs/report/main.tex and docs/report/sections/*.tex.
//
//   node docs/report/check_language.mjs
//
// It strips LaTeX commands, code listings, tables of code names and TikZ drawings, then measures
// sentence length and searches for words and patterns that we avoid.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MAX_WORDS = 25;

const FORBIDDEN = [
  "leverag\\w*", "robust\\w*", "seamless\\w*", "comprehensive\\w*", "holistic\\w*", "delv\\w*",
  "ensur\\w*", "cutting-edge", "state-of-the-art", "furthermore", "moreover", "it is worth noting",
  "in today's", "crucial\\w*", "pivotal\\w*", "tapestry", "landscape\\w*", "utiliz\\w*", "facilitat\\w*",
  "streamlin\\w*", "game-chang\\w*", "empower\\w*", "unlock\\w*", "paradigm\\w*", "synerg\\w*",
  "testament", "realm", "myriad", "plethora", "intricate\\w*", "elevat\\w*", "foster\\w*",
  "subagent", "sub-agent", "ai agent", "development session", "claude", "chatgpt",
  "this section provides", "this ensures",
];

function stripLatex(src) {
  let t = src;
  t = t.replace(/(^|[^\\])%.*$/gm, "$1");
  t = t.replace(/\\begin\{lstlisting\}[\s\S]*?\\end\{lstlisting\}/g, " ");
  t = t.replace(/\\begin\{tikzpicture\}[\s\S]*?\\end\{tikzpicture\}/g, " ");
  t = t.replace(/\\(begin|end)\{[^}]*\}(\[[^\]]*\])?(\{[^}]*\})?/g, "\n");
  t = t.replace(/\\autoref\{[^}]*\}/g, "Table 1");
  t = t.replace(/\\(label|includegraphics|input|url|needspace|vspace|hspace|rowcolor|arrayrulecolor|color)(\[[^\]]*\])?\{[^}]*\}/g, " ");
  t = t.replace(/\\(toprule|midrule|bottomrule|hline|endfirsthead|endhead|endfoot|endlastfoot|centering|par|smallskip|noindent|appendix|clearpage)\b/g, "\n");
  t = t.replace(/\\\\(\[[^\]]*\])?/g, "\n");
  t = t.replace(/\\code\{[^{}]*(\{[^{}]*\}[^{}]*)*\}/g, " CODE ");
  t = t.replace(/\\(shotframe|var)\{[^{}]*\}/g, " ");
  t = t.replace(/\\(section|subsection|subsubsection\*?|textbf|textit|emph|textcolor\{[^}]*\}|ph|caption)\*?\{/g, " {");
  t = t.replace(/\\(newline|textsuperscript|textcolor)\b/g, "\n");
  t = t.replace(/\\[a-zA-Z]+\*?/g, " ");
  t = t.replace(/[{}]/g, " ");
  t = t.replace(/&/g, "\n");
  t = t.replace(/\\([%$#_&])/g, "$1");
  return t
    .split("\n")
    .map((l) => l.replace(/[“”]/g, '"').replace(/’/g, "'").replace(/\s+/g, " ").trim())
    .filter(Boolean)
    // source lines of the vendor list quote official titles and URLs
    .filter((l) => !/^\[[WSBHR]\d\] /.test(l));
}

export function sentences(block) {
  return block.split(/(?<=[.!?])\s+(?=[A-Z"'(\[0-9])/).map((s) => s.trim()).filter(Boolean);
}
const words = (s) => s.split(/\s+/).filter((w) => /[A-Za-z0-9]/.test(w));

export function checkLanguage(src) {
  const blocks = stripLatex(src);
  const all = [];
  for (const b of blocks) for (const s of sentences(b)) all.push({ s, n: words(s).length });
  const total = all.reduce((a, x) => a + x.n, 0);
  const longest = [...all].sort((a, b) => b.n - a.n).slice(0, 5);
  const longSentences = all.filter((x) => x.n > MAX_WORDS);
  const text = blocks.join("\n");
  const forbidden = [];
  for (const f of FORBIDDEN) {
    const hits = text.match(new RegExp(`\\b${f}`, "gi"));
    if (hits) forbidden.push({ word: f, count: hits.length });
  }
  const notOnly = (text.match(/not only[^.]*\bbut also\b/gi) || []).length;
  if (notOnly) forbidden.push({ word: "not only ... but also", count: notOnly });
  const emoji = (text.match(/\p{Extended_Pictographic}/gu) || []).length;
  if (emoji) forbidden.push({ word: "emoji", count: emoji });
  const prose = all.filter((x) => x.n >= 6);
  const avgProse = prose.length ? prose.reduce((a, x) => a + x.n, 0) / prose.length : 0;
  return { sentences: all.length, words: total, average: total / Math.max(all.length, 1), averageProse: avgProse, proseSentences: prose.length, longest, longSentences, forbidden };
}

export function formatLanguageReport(r) {
  const lines = [
    "Language check",
    `  fragments and sentences checked : ${r.sentences} (${r.words} words)`,
    `  average length, all fragments   : ${r.average.toFixed(1)} words`,
    `  average length, sentences of 6+ : ${r.averageProse.toFixed(1)} words (${r.proseSentences} sentences)`,
    `  longest sentence                : ${r.longest[0]?.n ?? 0} words`,
    `  sentences longer than ${MAX_WORDS} words : ${r.longSentences.length}`,
    `  forbidden words and patterns    : ${r.forbidden.length ? r.forbidden.map((f) => `${f.word} x${f.count}`).join(", ") : "none"}`,
    "  five longest:",
    ...r.longest.map((x) => `    ${x.n}: ${x.s.slice(0, 140)}${x.s.length > 140 ? "..." : ""}`),
  ];
  if (r.longSentences.length) {
    lines.push("  too long:");
    for (const x of r.longSentences) lines.push(`    ${x.n}: ${x.s}`);
  }
  return lines.join("\n");
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const files = [path.join(HERE, "main.tex"), ...fs.readdirSync(path.join(HERE, "sections")).sort().map((f) => path.join(HERE, "sections", f))];
  // main.tex: only the part between \begin{document} and the end (cover text and body)
  const src = files.map((f) => fs.readFileSync(f, "utf8")).join("\n");
  const body = src.split("\\begin{document}").pop();
  const r = checkLanguage(body);
  const out = formatLanguageReport(r);
  fs.writeFileSync(path.join(HERE, "language_check.txt"), out + "\n", "utf8");
  console.log(out);
  if (r.longSentences.length || r.forbidden.length) process.exitCode = 1;
}
