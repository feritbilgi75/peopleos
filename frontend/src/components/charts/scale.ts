/** Pure helpers for the chart components: scales, ticks, text estimates and path strings. */

export type Point = { x: number; y: number } | null;

const round = (n: number) => Math.round(n * 100) / 100;

export const defaultFormat = (n: number) => new Intl.NumberFormat("en", { maximumFractionDigits: 1 }).format(n);

/** Instrument Sans averages about 0.56 em per character; good enough to reserve room and thin labels. */
export const textWidth = (s: string, px = 12) => Math.ceil(s.length * px * 0.58);

export function truncate(s: string, maxChars: number) {
  if (s.length <= maxChars) return s;
  return maxChars <= 1 ? s.slice(0, Math.max(maxChars, 0)) : `${s.slice(0, maxChars - 1)}…`;
}

export const clamp = (n: number, lo: number, hi: number) => Math.min(Math.max(n, lo), hi);

/** Rounds a span to 1, 2, 5 or 10 times a power of ten. */
function niceNumber(span: number, roundDown: boolean) {
  const exp = Math.floor(Math.log10(span));
  const f = span / 10 ** exp;
  const nice = roundDown ? (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) : f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10;
  return nice * 10 ** exp;
}

/** Tick values with round steps that cover [min, max]. */
export function niceTicks(min: number, max: number, count = 5) {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return { ticks: [0, 1], min: 0, max: 1 };
  if (min === max) {
    const pad = Math.abs(min) * 0.1 || 1;
    min -= pad;
    max += pad;
  }
  const step = niceNumber(niceNumber(max - min, false) / (count - 1), true);
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const decimals = Math.max(0, -Math.floor(Math.log10(step)));
  const ticks: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Number(v.toFixed(decimals)));
  return { ticks, min: lo, max: hi };
}

/** Linear map from the value domain to a pixel range. */
export const linear = (d0: number, d1: number, r0: number, r1: number) => (v: number) =>
  d1 === d0 ? (r0 + r1) / 2 : r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);

/** One path for a series. A null point ends the run, so the line has a real gap there. */
export function linePath(points: Point[]) {
  let d = "";
  let pen = false;
  for (const p of points) {
    if (!p) {
      pen = false;
      continue;
    }
    d += `${pen ? "L" : "M"}${round(p.x)} ${round(p.y)}`;
    pen = true;
  }
  return d;
}

/** A filled band between two edges, one closed shape per run where both edges have values. */
export function bandPath(high: Point[], low: Point[]) {
  let d = "";
  let run: number[] = [];
  const flush = () => {
    if (run.length > 1) {
      const top = run.map((i, k) => `${k ? "L" : "M"}${round(high[i]!.x)} ${round(high[i]!.y)}`).join("");
      const bottom = [...run].reverse().map((i) => `L${round(low[i]!.x)} ${round(low[i]!.y)}`).join("");
      d += `${top}${bottom}Z`;
    }
    run = [];
  };
  high.forEach((h, i) => {
    if (h && low[i]) run.push(i);
    else flush();
  });
  flush();
  return d;
}

/** Spreads labels vertically so none overlaps its neighbour, keeping them inside [lo, hi]. */
export function spreadLabels(ys: number[], gap: number, lo: number, hi: number) {
  const order = ys.map((y, i) => ({ y, i })).sort((a, b) => a.y - b.y);
  let prev = lo - gap;
  for (const o of order) {
    o.y = Math.max(o.y, prev + gap);
    prev = o.y;
  }
  let next = hi + gap;
  for (const o of [...order].reverse()) {
    o.y = Math.min(o.y, next - gap);
    next = o.y;
  }
  const out = [...ys];
  for (const o of order) out[o.i] = o.y;
  return out;
}
