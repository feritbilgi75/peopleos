import { useState, type CSSProperties, type ReactNode } from "react";
import { clamp, defaultFormat, linear, niceTicks, textWidth, truncate } from "./scale";
import { ChartEmpty, ChartOverlay, ChartTable, Readout, useChartContext, useChartWidth, type OverlayItem } from "./shared";
import { TONE_CLASS, type Tone } from "./tones";

export interface BarDatum {
  id: string;
  label: string;
  /** null is a hidden value: no bar, the hidden text is written instead. */
  value: number | null;
  /** Written next to the value and drawn as a tick across the bar (a skill gap's target, for example). */
  target?: number;
  tone?: Tone;
}

export interface BarChartProps {
  title: string;
  summary: string;
  data: BarDatum[];
  orientation?: "horizontal" | "vertical";
  format?: (n: number) => string;
  /** Name of the target in words, for the legend and the table: "Target". */
  targetLabel?: string;
  categoryHeader?: string;
  valueHeader?: string;
  hiddenText?: string;
  hiddenNote?: string;
  height?: number;
  emptyTitle?: string;
  emptyText?: string;
}

const ROW = 40;
const BAR = 12;
const stagger = (i: number): CSSProperties => ({ "--i": i }) as CSSProperties;

/**
 * Bars from a zero line. Horizontal by default: each label sits above its bar so long names
 * never get cut, and the value is written at the end of the bar. Vertical is for a few short labels.
 * Signed values grow to either side of the zero line.
 */
export function BarChart({
  title, summary, data, orientation = "horizontal", format = defaultFormat, targetLabel = "Target", categoryHeader = "Group", valueHeader = "Value",
  hiddenText = "Hidden", hiddenNote = "Bars written as hidden are left out because too few people are behind them.", height, emptyTitle = "No data to chart yet", emptyText,
}: BarChartProps) {
  const { showTable, inFigure } = useChartContext();
  const [boxRef, width] = useChartWidth();
  const [hover, setHover] = useState<number | null>(null);
  const [focus, setFocus] = useState<number | null>(null);

  const anyValue = data.some((d) => d.value !== null);
  if (data.length === 0 || !anyValue) return <ChartEmpty title={emptyTitle}>{emptyText}</ChartEmpty>;

  const hasTarget = data.some((d) => d.target !== undefined);
  const hasHidden = data.some((d) => d.value === null);
  const headers = [categoryHeader, valueHeader, ...(hasTarget ? [targetLabel] : [])];
  const text = (v: number | null) => (v === null ? hiddenText : format(v));
  const rows = data.map((d) => ({ key: d.id, cells: [d.label, text(d.value), ...(hasTarget ? [d.target === undefined ? "" : format(d.target)] : [])] }));
  const table = <ChartTable caption={title} headers={headers} rows={rows} />;
  if (showTable) return <div ref={boxRef}>{table}</div>;

  const nums = data.flatMap((d) => [d.value, d.target]).filter((v): v is number => v !== null && v !== undefined);
  const vMin = Math.min(0, ...nums);
  const vMax = Math.max(0, ...nums) || 1;
  const horizontal = orientation === "horizontal";
  const active = hover ?? focus;
  const valueText = (d: BarDatum) => (d.value === null ? hiddenText : `${format(d.value)}${d.target !== undefined ? ` (${targetLabel.toLowerCase()} ${format(d.target)})` : ""}`);
  const label = (d: BarDatum) => `${d.label}: ${valueText(d)}`;
  const ariaProps = inFigure ? { "aria-label": title } : { "aria-label": `${title}. ${summary}` };

  let h: number;
  let items: OverlayItem[];
  let body: ReactNode;

  if (horizontal) {
    const labelRoom = Math.min(Math.max(...data.map((d) => textWidth(valueText(d), 13))), width * 0.5);
    const hasNeg = vMin < 0;
    const left = hasNeg ? labelRoom + 8 : 2;
    const right = vMax > 0 ? labelRoom + 12 : 2;
    const x = linear(vMin, vMax, left, width - right);
    const zero = x(0);
    h = data.length * ROW + 4;
    items = data.map((d, i) => ({ key: d.id, left: 0, top: i * ROW, width, height: ROW, label: label(d) }));
    body = (
      <>
        {data.map((d, i) => {
          const top = i * ROW;
          const by = top + 19;
          const v = d.value;
          const tone = TONE_CLASS[d.tone ?? "ink"];
          const xv = v === null ? zero : x(v);
          const endX = v === null ? zero : (v >= 0 ? Math.max(xv, d.target !== undefined ? x(d.target) : xv) : Math.min(xv, d.target !== undefined ? x(d.target) : xv));
          return (
            <g key={d.id}>
              <rect x={0} y={top} width={width} height={ROW} className="chart-cursor fill-sunken" style={{ opacity: active === i ? 1 : 0 }} />
              <text x={0} y={top + 13} dominantBaseline="middle" className="fill-ink t-small" style={{ fontWeight: 560 }}>{truncate(d.label, Math.floor(width / 7.2))}</text>
              {v !== null && (
                <rect
                  x={Math.min(zero, xv)} y={by} width={Math.max(Math.abs(xv - zero), v === 0 ? 0 : 1)} height={BAR}
                  className={`${tone.fill} chart-grow-x`} style={{ ...stagger(i), transformOrigin: v >= 0 ? "left center" : "right center" }}
                />
              )}
              {d.target !== undefined && (
                <rect x={x(d.target) - 2.5} y={by - 4} width={5} height={BAR + 8} className="fill-ink stroke-surface chart-late" strokeWidth={1.5} />
              )}
              <text
                x={v !== null && v < 0 ? endX - 8 : endX + 8} y={by + BAR / 2} dominantBaseline="middle"
                textAnchor={v !== null && v < 0 ? "end" : "start"} className="fill-ink t-small tabular chart-late"
              >
                {valueText(d)}
              </text>
            </g>
          );
        })}
        {hasNeg && <line x1={zero} x2={zero} y1={0} y2={h - 4} strokeWidth={1.5} className="stroke-muted" />}
      </>
    );
  } else {
    h = height ?? (width < 480 ? 240 : 300);
    const { ticks, min: dMin, max: dMax } = niceTicks(vMin, vMax, 5);
    const tickText = ticks.map((t) => format(t));
    const left = clamp(Math.max(...tickText.map((t) => textWidth(t))) + 14, 34, 96);
    const top = 14;
    const bottom = h - 30;
    const y = linear(dMin, dMax, bottom, top);
    const band = (width - left - 8) / data.length;
    const bw = clamp(band * 0.6, 6, 44);
    const cx = (i: number) => left + band * (i + 0.5);
    const every = Math.max(1, Math.ceil(28 / band));
    const chars = Math.max(Math.floor((band * every - 4) / 6.8), 2);
    const fits = band >= Math.max(...data.map((d) => textWidth(valueText(d).split(" (")[0]!))) + 4;
    items = data.map((d, i) => ({ key: d.id, left: cx(i) - band / 2, top, width: band, height: bottom - top, label: label(d) }));
    body = (
      <>
        {ticks.map((t, k) => (
          <g key={t}>
            <line x1={left} x2={width - 8} y1={y(t)} y2={y(t)} className={t === 0 ? "stroke-muted" : "stroke-line"} strokeWidth={t === 0 ? 1.5 : 1} />
            <text x={left - 8} y={y(t)} textAnchor="end" dominantBaseline="middle" className="fill-muted t-micro tabular">{tickText[k]}</text>
          </g>
        ))}
        {data.map((d, i) => {
          const v = d.value;
          const tone = TONE_CLASS[d.tone ?? "ink"];
          const yv = v === null ? y(0) : y(v);
          return (
            <g key={d.id}>
              <rect x={cx(i) - band / 2} y={top} width={band} height={bottom - top} className="chart-cursor fill-sunken" style={{ opacity: active === i ? 0.7 : 0 }} />
              {v !== null && (
                <rect
                  x={cx(i) - bw / 2} y={Math.min(y(0), yv)} width={bw} height={Math.max(Math.abs(yv - y(0)), v === 0 ? 0 : 1)}
                  className={`${tone.fill} chart-grow-y`} style={{ ...stagger(i), transformOrigin: v >= 0 ? "center bottom" : "center top" }}
                />
              )}
              {d.target !== undefined && <rect x={cx(i) - bw / 2 - 4} y={y(d.target) - 1.5} width={bw + 8} height={4} className="fill-ink stroke-surface chart-late" strokeWidth={1.5} />}
              {v !== null && fits && (
                <text x={cx(i)} y={(v >= 0 ? Math.min(yv, d.target !== undefined ? y(d.target) : yv) - 8 : Math.max(yv, d.target !== undefined ? y(d.target) : yv) + 14)} textAnchor="middle" className="fill-ink t-small tabular chart-late">{format(v)}</text>
              )}
              {v === null && <text x={cx(i)} y={y(0) - 8} textAnchor="middle" className="fill-muted t-small">–</text>}
              {i % every === 0 && <text x={cx(i)} y={h - 10} textAnchor="middle" className="fill-muted t-micro">{truncate(d.label, chars)}</text>}
            </g>
          );
        })}
      </>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <div ref={boxRef} className="relative w-full min-w-0">
        <svg role="img" {...ariaProps} width={width} height={h} viewBox={`0 0 ${width} ${h}`} className="block max-w-full overflow-visible">
          <title>{title}</title>
          {!inFigure && <desc>{summary}</desc>}
          {body}
        </svg>
        <ChartOverlay items={items} groupLabel={`${title}: one entry per ${categoryHeader.toLowerCase()}. Use the arrow keys to move.`} onHover={setHover} onFocusAt={setFocus} />
      </div>
      <Readout text={active === null ? null : label(data[active]!)} hint="Hover, tap or use the arrow keys to read a value." />
      {hasTarget && (
        <p className="flex items-center gap-2 t-small text-muted">
          <svg aria-hidden width={14} height={14}><rect x={5.5} y={0} width={3} height={14} className="fill-ink" /></svg>
          {targetLabel}: the tick across a bar, also written after the value.
        </p>
      )}
      {hasHidden && <p className="t-small text-muted measure">{hiddenNote}</p>}
      {table}
    </div>
  );
}
