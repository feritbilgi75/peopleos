import { useId, type CSSProperties } from "react";
import { defaultFormat } from "./scale";
import { ChartEmpty, ChartTable, useChartContext, useChartWidth, useRoving } from "./shared";

export interface StackedSegment {
  id: string;
  label: string;
}

export interface StackedRow {
  id: string;
  label: string;
  /** One count per segment, in the order of `segments`. null is a hidden row: written as text, no bar. */
  values: number[] | null;
}

export interface StackedBarProps {
  title: string;
  summary: string;
  /** Up to four. Each has its own fill pattern, so the bars do not depend on colour. */
  segments: StackedSegment[];
  rows: StackedRow[];
  /** true: every bar fills the width and shows shares. false: bars share one scale and show counts. */
  normalize?: boolean;
  format?: (n: number) => string;
  categoryHeader?: string;
  totalHeader?: string;
  hiddenText?: string;
  emptyTitle?: string;
  emptyText?: string;
}

const stagger = (i: number): CSSProperties => ({ "--i": i }) as CSSProperties;
const BAR_H = 14;

/** Fill for segment k: solid, hatched, light and dotted. Patterns are defined per svg. */
function Patterns({ id }: { id: string }) {
  return (
    <defs>
      <pattern id={`${id}-1`} patternUnits="userSpaceOnUse" width={6} height={6} patternTransform="rotate(45)">
        <rect width={6} height={6} className="fill-warning-soft" />
        <rect width={2.5} height={6} className="fill-warning" />
      </pattern>
      <pattern id={`${id}-3`} patternUnits="userSpaceOnUse" width={6} height={6}>
        <rect width={6} height={6} className="fill-neutral-soft" />
        <circle cx={3} cy={3} r={1.4} className="fill-neutral" />
      </pattern>
    </defs>
  );
}
const fillFor = (id: string, k: number) => (k === 1 || k === 3 ? { fill: `url(#${id}-${k})` } : {});
const FILL_CLASS = ["fill-success", "", "fill-neutral-soft", ""];

/**
 * One stacked bar per row, with the numbers written as text above it and a legend that names
 * each pattern. The picture is never the only carrier: the text line has every value.
 */
export function StackedBar({
  title, summary, segments, rows, normalize = true, format = defaultFormat, categoryHeader = "Group", totalHeader = "Total",
  hiddenText = "Hidden", emptyTitle = "No data to chart yet", emptyText,
}: StackedBarProps) {
  const { showTable, inFigure } = useChartContext();
  const [boxRef, width] = useChartWidth();
  const uid = useId().replace(/:/g, "");
  const itemProps = useRoving(rows.length, {});

  if (rows.length === 0 || segments.length === 0 || rows.every((r) => r.values === null)) return <ChartEmpty title={emptyTitle}>{emptyText}</ChartEmpty>;

  const total = (r: StackedRow) => (r.values ?? []).reduce((a, b) => a + b, 0);
  const percent = (v: number, t: number) => (t === 0 ? 0 : Math.round((v / t) * 100));
  const parts = (r: StackedRow) =>
    segments.map((s, k) => `${s.label} ${format(r.values?.[k] ?? 0)}${normalize ? ` (${percent(r.values?.[k] ?? 0, total(r))}%)` : ""}`);
  const headers = [categoryHeader, ...segments.map((s) => s.label), totalHeader];
  const tableRows = rows.map((r) => ({ key: r.id, cells: [r.label, ...segments.map((_, k) => (r.values ? format(r.values[k] ?? 0) : hiddenText)), r.values ? format(total(r)) : hiddenText] }));
  const table = <ChartTable caption={title} headers={headers} rows={tableRows} />;
  if (showTable) return <div ref={boxRef}>{table}</div>;

  const scaleMax = Math.max(...rows.map(total), 1);

  return (
    <div className="flex flex-col gap-3">
      {!inFigure && <p className="sr-only">{summary}</p>}
      <div ref={boxRef} role="group" aria-label={`${title}: one entry per ${categoryHeader.toLowerCase()}. Use the arrow keys to move.`} className="flex w-full min-w-0 flex-col">
        {rows.map((r, i) => {
          let x = 0;
          const label = r.values ? `${r.label}: ${parts(r).join("; ")}` : `${r.label}: ${hiddenText}`;
          return (
            <div key={r.id} role="img" aria-label={label} className="flex flex-col gap-1.5 rounded-sm py-2.5 hover:bg-sunken/60" {...itemProps(i)}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-4">
                <p className="t-body" style={{ fontWeight: 560 }}>{r.label}</p>
                <p className="t-small tabular text-muted">{r.values ? parts(r).join(" · ") : hiddenText}</p>
              </div>
              <svg aria-hidden width={width} height={BAR_H} viewBox={`0 0 ${width} ${BAR_H}`} className="block max-w-full">
                <Patterns id={`${uid}${i}`} />
                <rect width={width} height={BAR_H} className="fill-sunken" />
                {r.values?.map((v, k) => {
                  const w = (v / (normalize ? total(r) || 1 : scaleMax)) * width;
                  const rect = (
                    <rect
                      key={segments[k]?.id ?? k} x={x} width={Math.max(w, 0)} height={BAR_H}
                      className={`${FILL_CLASS[k % 4]} stroke-surface chart-grow-x`} strokeWidth={2} paintOrder="stroke"
                      {...fillFor(`${uid}${i}`, k % 4)} style={{ ...stagger(i), transformOrigin: "left center" }}
                    />
                  );
                  x += Math.max(w, 0);
                  return rect;
                })}
              </svg>
            </div>
          );
        })}
      </div>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 t-small text-muted">
        {segments.map((s, k) => (
          <li key={s.id} className="flex items-center gap-2">
            <svg aria-hidden width={22} height={12} className="shrink-0">
              <Patterns id={`${uid}k${k}`} />
              <rect width={22} height={12} className={`${FILL_CLASS[k % 4]} stroke-neutral`} strokeWidth={1} {...fillFor(`${uid}k${k}`, k % 4)} />
            </svg>
            {s.label}
          </li>
        ))}
      </ul>
      {table}
    </div>
  );
}
