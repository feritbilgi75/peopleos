import { linePath, linear, type Point } from "./scale";
import { TONE_CLASS, type Tone } from "./tones";
import "./charts.css";

/**
 * A tiny trend line for a list row. It is decoration for sighted readers: it is hidden from
 * assistive technology and the row's own text must carry the value and the change.
 * A null value is a gap. Fewer than two values draws an empty box of the same size, so rows align.
 */
export function Sparkline({ values, width = 96, height = 28, tone = "ink" }: { values: (number | null)[]; width?: number; height?: number; tone?: Tone }) {
  const nums = values.filter((v): v is number => v !== null);
  if (nums.length < 2) return <span aria-hidden className="inline-block shrink-0" style={{ width, height }} />;
  const pad = 4;
  const lo = Math.min(...nums);
  const hi = Math.max(...nums);
  const x = linear(0, values.length - 1, pad, width - pad);
  const y = lo === hi ? () => height / 2 : linear(lo, hi, height - pad, pad);
  const pts: Point[] = values.map((v, i) => (v === null ? null : { x: x(i), y: y(v) }));
  const last = [...pts].reverse().find((p) => p !== null)!;
  const cls = TONE_CLASS[tone];
  return (
    <svg aria-hidden focusable="false" width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="inline-block shrink-0 overflow-visible">
      <path d={linePath(pts)} pathLength={1} fill="none" strokeWidth={1.75} strokeLinejoin="round" className={`${cls.stroke} chart-draw`} />
      <circle cx={last.x} cy={last.y} r={2.75} className={`${cls.fill} chart-late`} />
    </svg>
  );
}
