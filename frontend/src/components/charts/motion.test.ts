import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

/**
 * jsdom does not run CSS, so reduced motion and the "no hand-picked time" rule are checked
 * on the stylesheet and the sources themselves.
 */
const dir = join(process.cwd(), "src/components/charts");
const read = (f: string) => readFileSync(join(dir, f), "utf8");
const css = read("charts.css");
const stripped = css.replace(/\/\*[\s\S]*?\*\//g, "");
const reduced = stripped.slice(stripped.indexOf("@media (prefers-reduced-motion: reduce)"));
const base = stripped.slice(0, stripped.indexOf("@media (prefers-reduced-motion: reduce)"));
const sources = readdirSync(dir).filter((f) => /\.tsx?$/.test(f) && !f.endsWith(".test.tsx") && !f.endsWith(".test.ts"));

describe("chart motion", () => {
  it("has a reduced-motion block", () => {
    expect(reduced.startsWith("@media (prefers-reduced-motion: reduce)")).toBe(true);
  });

  it("switches off every class that animates or transitions", () => {
    const animated = [...base.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
      .filter(([, , body]) => /animation|transition/.test(body!))
      .flatMap(([, sel]) => [...sel!.matchAll(/\.chart-[\w-]+/g)].map((m) => m[0]));
    expect(animated.length).toBeGreaterThanOrEqual(5);
    for (const cls of new Set(animated)) {
      const rule = [...reduced.matchAll(/([^{}]+)\{([^{}]*)\}/g)].find(([, sel]) => sel!.includes(cls));
      expect(rule, `${cls} has no reduced-motion rule`).toBeTruthy();
      expect(rule![2]).toMatch(/animation:\s*none|transition:\s*none/);
    }
  });

  it("leaves a drawn line fully drawn when motion is off", () => {
    expect(reduced).toMatch(/\.chart-draw\s*\{[^}]*stroke-dashoffset:\s*0/);
  });

  it("takes time and curve from the spring in motion.css, with no time written by hand", () => {
    expect(base).not.toMatch(/\d(ms|s)\b/);
    expect(base).not.toMatch(/cubic-bezier|ease-in|ease-out|(?<![-\w])ease(?![-\w])/);
    expect(base).toContain("var(--enter-time)");
    expect(base).toContain("var(--enter-ease)");
  });

  it("uses only classes the stylesheet defines", () => {
    const defined = new Set([...css.matchAll(/\.(chart-[\w-]+)/g)].map((m) => m[1]));
    const used = new Set(sources.flatMap((f) => [...read(f).matchAll(/["'` ](chart-[a-z-]+)/g)].map((m) => m[1]!)));
    for (const c of used) expect(defined.has(c), `${c} is not in charts.css`).toBe(true);
  });

  it("writes no duration, easing, timer or raw colour in any component", () => {
    for (const f of sources) {
      const src = read(f).replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
      expect(src, f).not.toMatch(/cubic-bezier|ease-in|ease-out|duration|setTimeout|setInterval|requestAnimationFrame/);
      expect(src, f).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
      expect(src, f).not.toMatch(/\brgba?\(|\bhsla?\(/);
    }
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });

  it("takes every colour from tokens: only token utilities in classes, no accent as a data colour", () => {
    const tones = read("tones.tsx").replace(/\/\*[\s\S]*?\*\//g, "");
    expect(tones).not.toMatch(/accent/);
    for (const f of sources.filter((s) => !s.includes("tones"))) {
      const src = read(f);
      // `stroke-accent` is the keyboard focus ring on the cursor, not a series colour.
      const accentUses = [...src.matchAll(/(?:fill|stroke|bg|text)-accent/g)].map((m) => m[0]);
      for (const u of accentUses) expect(u, f).toBe("stroke-accent");
    }
  });
});
