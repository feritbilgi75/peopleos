/**
 * Series colours. Tokens only; the blue accent is reserved for focus and is never a data colour.
 * Every tone is at least 5.3:1 on the white surface (DESIGN_SYSTEM.md §2), so end labels and
 * values written in a tone pass 4.5:1. Colour never carries meaning alone: each series also has
 * a marker shape, a direct label and a row in the table.
 */
export type Tone = "ink" | "success" | "warning" | "neutral" | "danger";

export const TONE_ORDER: Tone[] = ["ink", "success", "warning", "neutral", "danger"];

export const TONE_CLASS: Record<Tone, { stroke: string; fill: string }> = {
  ink: { stroke: "stroke-ink", fill: "fill-ink" },
  success: { stroke: "stroke-success", fill: "fill-success" },
  warning: { stroke: "stroke-warning", fill: "fill-warning" },
  neutral: { stroke: "stroke-neutral", fill: "fill-neutral" },
  danger: { stroke: "stroke-danger", fill: "fill-danger" },
};

export const toneAt = (i: number, tone?: Tone): Tone => tone ?? TONE_ORDER[i % TONE_ORDER.length]!;

export type MarkerShape = "circle" | "square" | "diamond" | "triangle";
export const MARKERS: MarkerShape[] = ["circle", "square", "diamond", "triangle"];

/** SVG for one marker centred on (0, 0); the caller positions it. */
export function Marker({ shape, r, className }: { shape: MarkerShape; r: number; className?: string }) {
  switch (shape) {
    case "square":
      return <rect x={-r} y={-r} width={2 * r} height={2 * r} className={className} />;
    case "diamond":
      return <polygon points={`0,${-r * 1.3} ${r * 1.3},0 0,${r * 1.3} ${-r * 1.3},0`} className={className} />;
    case "triangle":
      return <polygon points={`0,${-r * 1.25} ${r * 1.2},${r * 0.95} ${-r * 1.2},${r * 0.95}`} className={className} />;
    default:
      return <circle r={r} className={className} />;
  }
}
