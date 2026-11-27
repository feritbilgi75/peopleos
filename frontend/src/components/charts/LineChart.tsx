import { useState, type CSSProperties } from "react";
import { bandPath, clamp, defaultFormat, linePath, linear, niceTicks, spreadLabels, textWidth, truncate, type Point } from "./scale";
import { ChartEmpty, ChartOverlay, ChartTable, Readout, useChartContext, useChartWidth, type OverlayItem } from "./shared";
import { MARKERS, Marker, TONE_CLASS, toneAt, type Tone } from "./tones";

export interface LineSeries {
  id: string;
  label: string;
  /** One value per category. null is a hidden value: the line has a gap there. */
  values: (number | null)[];
  tone?: Tone;
  /** Optional range around the line (for example an approximate 95% interval). */
  low?: (number | null)[];
  high?: (number | null)[];
}

export interface LineChartProps {
  /** Short accessible name, for example "Headcount, last 24 months". */
  title: string;
  /** One sentence in plain words. Read by screen readers when the chart is not inside a ChartFigure. */
  summary: string;
  categories: string[];
  series: LineSeries[];
  /** Index of the first forecast category. From there the line is dashed and the zone is shaded. */
  forecastFrom?: number;
  forecastLabel?: string;
  bandLabel?: string;
  format?: (n: number) => string;
  categoryHeader?: string;
  hiddenText?: string;
  hiddenNote?: string;
  /** Start the value axis at zero. Off by default so a slow trend stays readable. */
  zeroBased?: boolean;
  height?: number;
  emptyTitle?: string;
  emptyText?: string;
}

const M = { top: 14, bottom: 28 };
const END_LABEL_MIN_WIDTH = 480;

export function LineChart({
  title, summary, categories, series, forecastFrom, forecastLabel = "Forecast", bandLabel = "Range", format = defaultFormat,
  categoryHeader = "Period", hiddenText = "Hidden", hiddenNote = "Gaps in a line are values that are hidden because too few people are behind them.",
  zeroBased, height, emptyTitle = "No data to chart yet", emptyText,
}: LineChartProps) {
  const { showTable, inFigure } = useChartContext();
  const [boxRef, width] = useChartWidth();
  const [hover, setHover] = useState<number | null>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const [cursor, setCursor] = useState(0);

  const n = categories.length;
  const anyValue = series.some((s) => s.values.some((v) => v !== null));
  if (n === 0 || series.length === 0 || !anyValue) return <ChartEmpty title={emptyTitle}>{emptyText}</ChartEmpty>;

  const fc = forecastFrom !== undefined && forecastFrom >= 0 && forecastFrom < n ? forecastFrom : null;
  const isForecast = (i: number) => fc !== null && i >= fc;
  const hasBand = series.some((s) => s.low && s.high);
  const hasHidden = series.some((s) => s.values.some((v) => v === null));

  // Rows for the table: the same numbers the picture shows, forecast rows marked in words.
  const rangeCols = series.filter((s) => s.low && s.high);
  const headers = [categoryHeader, ...series.map((s) => s.label), ...rangeCols.flatMap((s) => [`${s.label}, ${bandLabel.toLowerCase()} from`, `${s.label}, ${bandLabel.toLowerCase()} to`])];
  const show = (v: number | null | undefined) => (v === null || v === undefined ? hiddenText : format(v));
  const rows = categories.map((c, i) => ({
    key: `${i}`,
    cells: [isForecast(i) ? `${c} (${forecastLabel.toLowerCase()})` : c, ...series.map((s) => show(s.values[i])), ...rangeCols.flatMap((s) => [show(s.low?.[i]), show(s.high?.[i])])],
  }));
  const table = <ChartTable caption={title} headers={headers} rows={rows} />;
  if (showTable) return <div ref={boxRef}>{table}</div>;

  // Layout in real pixels at the measured width.
  const h = height ?? (width < 480 ? 220 : 280);
  const nums = series.flatMap((s) => [...s.values, ...(s.low ?? []), ...(s.high ?? [])]).filter((v): v is number => v !== null);
  const lo = Math.min(...nums, ...(zeroBased ? [0] : []));
  const hi = Math.max(...nums, ...(zeroBased ? [0] : []));
  const { ticks, min: dMin, max: dMax } = niceTicks(lo, hi, h < 240 ? 4 : 5);
  const tickText = ticks.map((t) => format(t));
  const left = clamp(Math.max(...tickText.map((t) => textWidth(t))) + 14, 34, 96);
  const endLabels = width >= END_LABEL_MIN_WIDTH;
  const labelRoom = endLabels ? Math.min(Math.max(...series.map((s) => textWidth(s.label))), width * 0.28) : 0;
  const right = Math.max(endLabels ? labelRoom + 14 : 12, textWidth(categories[n - 1] ?? "") / 2 + 4);
  const top = M.top;
  const bottom = h - M.bottom;
  const x = (i: number) => (n === 1 ? (left + width - right) / 2 : left + (i * (width - right - left)) / (n - 1));
  const y = linear(dMin, dMax, bottom, top);
  const pts = (vals: (number | null)[] | undefined): Point[] => categories.map((_, i) => { const v = vals?.[i]; return v === null || v === undefined ? null : { x: x(i), y: y(v) }; });

  const slot = n > 1 ? (width - right - left) / (n - 1) : width;
  const every = Math.max(1, Math.ceil((Math.max(...categories.map((c) => textWidth(c))) + 12) / slot));
  const active = hover ?? focus;
  const markAll = n <= 14;
  const zoneX = fc !== null && fc > 0 ? (x(fc - 1) + x(fc)) / 2 : left;

  const lastIdx = series.map((s) => { for (let i = n - 1; i >= 0; i--) if (s.values[i] !== null && s.values[i] !== undefined) return i; return -1; });
  const endY = spreadLabels(series.map((s, k) => (lastIdx[k]! >= 0 ? y(s.values[lastIdx[k]!]!) : bottom)), 15, top + 6, bottom - 4);

  const label = (i: number) =>
    `${categories[i]}${isForecast(i) ? ` (${forecastLabel.toLowerCase()})` : ""}: ` +
    series.map((s) => {
      const v = s.values[i];
      const range = s.low?.[i] != null && s.high?.[i] != null ? `, ${bandLabel.toLowerCase()} ${format(s.low[i]!)} to ${format(s.high[i]!)}` : "";
      return `${s.label} ${show(v)}${v === null || v === undefined ? "" : range}`;
    }).join("; ");

  const step = n > 1 ? (width - right - left) / (n - 1) : width - right - left;
  // Columns meet halfway between points; the first and last are cut at the edge of the box.
  const items: OverlayItem[] = categories.map((_, i) => {
    const l = Math.max(0, x(i) - step / 2);
    const r = Math.min(width, x(i) + step / 2);
    return { key: `${i}`, left: l, top, width: r - l, height: bottom - top, label: label(i) };
  });
  const ariaProps = inFigure ? { "aria-label": title } : { "aria-label": `${title}. ${summary}` };
  const stagger = (i: number): CSSProperties => ({ "--i": i }) as CSSProperties;
  const shown = Math.min(cursor, n - 1);

  return (
    <div className="flex flex-col gap-2">
      <div ref={boxRef} className="relative w-full min-w-0">
        <svg role="img" {...ariaProps} width={width} height={h} viewBox={`0 0 ${width} ${h}`} className="block max-w-full overflow-visible">
          <title>{title}</title>
          {!inFigure && <desc>{summary}</desc>}
          {fc !== null && (
            <g className="chart-fade">
              <rect x={zoneX} y={top} width={Math.max(width - right - zoneX + 6, 0)} height={bottom - top} className="fill-sunken" />
              <text x={zoneX + 8} y={top + 12} className="fill-muted t-micro">{forecastLabel}</text>
            </g>
          )}
          {ticks.map((t, k) => (
            <g key={t}>
              <line x1={left} x2={width - right} y1={y(t)} y2={y(t)} className="stroke-line" strokeWidth={1} />
              <text x={left - 8} y={y(t)} textAnchor="end" dominantBaseline="middle" className="fill-muted t-micro tabular">{tickText[k]}</text>
            </g>
          ))}
          {categories.map((c, i) => (n - 1 - i) % every === 0 && (
            <text key={i} x={x(i)} y={h - 8} textAnchor="middle" className="fill-muted t-micro">{c}</text>
          ))}

          {series.map((s, k) => {
            if (!s.low || !s.high) return null;
            const d = bandPath(pts(s.high), pts(s.low));
            return d ? <path key={`b${s.id}`} d={d} className={`${TONE_CLASS[toneAt(k, s.tone)].fill} chart-fade`} fillOpacity={0.14} style={stagger(k)} /> : null;
          })}

          {series.map((s, k) => {
            const tone = TONE_CLASS[toneAt(k, s.tone)];
            const all = pts(s.values);
            const solid = fc === null ? all : all.map((p, i) => (i < fc ? p : null));
            const dashed = fc === null ? null : all.map((p, i) => (i >= fc - 1 ? p : null));
            return (
              <g key={s.id}>
                <path d={linePath(solid)} pathLength={1} fill="none" strokeWidth={2} strokeLinejoin="round" className={`${tone.stroke} chart-draw`} style={stagger(k)} />
                {dashed && <path d={linePath(dashed)} fill="none" strokeWidth={2} strokeDasharray="5 4" strokeLinejoin="round" className={`${tone.stroke} chart-fade`} style={stagger(k + 1)} />}
              </g>
            );
          })}

          {series.map((s, k) => {
            const tone = TONE_CLASS[toneAt(k, s.tone)];
            const shape = MARKERS[k % MARKERS.length]!;
            return (
              <g key={`m${s.id}`} className="chart-late">
                {s.values.map((v, i) => v !== null && v !== undefined && (markAll || i === lastIdx[k]) && (
                  <g key={i} transform={`translate(${x(i)} ${y(v)})`}><Marker shape={shape} r={3.5} className={`${tone.fill} stroke-surface`} /></g>
                ))}
              </g>
            );
          })}

          {endLabels && series.map((s, k) => lastIdx[k]! >= 0 && (
            <text key={`e${s.id}`} x={x(lastIdx[k]!) + 10} y={endY[k]} dominantBaseline="middle" className={`${TONE_CLASS[toneAt(k, s.tone)].fill} t-micro chart-late`}>
              {truncate(s.label, Math.floor(labelRoom / 7))}
            </text>
          ))}

          {/* Cursor: a line and one ring per series that glide to the active point (spring, see charts.css). */}
          <g className="chart-cursor" style={{ transform: `translate(${x(shown)}px, 0px)`, opacity: active === null ? 0 : 1 }}>
            <line x1={0} x2={0} y1={top} y2={bottom} className="stroke-line-strong" strokeWidth={1} />
          </g>
          {series.map((s, k) => {
            const v = s.values[shown];
            return (
              <g key={`c${s.id}`} className="chart-cursor" style={{ transform: `translate(${x(shown)}px, ${v === null || v === undefined ? top : y(v)}px)`, opacity: active === null || v === null || v === undefined ? 0 : 1 }}>
                <circle r={8} fill="none" strokeWidth={2} className="stroke-accent" />
                <Marker shape={MARKERS[k % MARKERS.length]!} r={4.5} className={`${TONE_CLASS[toneAt(k, s.tone)].fill} stroke-surface`} />
              </g>
            );
          })}
        </svg>
        <ChartOverlay
          items={items}
          groupLabel={`${title}: values by ${categoryHeader.toLowerCase()}. Use the arrow keys to move.`}
          onHover={(i) => { setHover(i); if (i !== null) setCursor(i); }}
          onFocusAt={(i) => { setFocus(i); if (i !== null) setCursor(i); }}
        />
      </div>
      <Readout text={active === null ? null : label(active)} hint="Hover, tap or use the arrow keys to read a value." />
      <ul className="flex flex-wrap gap-x-5 gap-y-1 t-small text-muted">
        {series.map((s, k) => (
          <li key={s.id} className="flex items-center gap-2">
            <svg aria-hidden width={30} height={12} className="shrink-0">
              <line x1={0} x2={30} y1={6} y2={6} strokeWidth={2} className={TONE_CLASS[toneAt(k, s.tone)].stroke} />
              <g transform="translate(15 6)"><Marker shape={MARKERS[k % MARKERS.length]!} r={3.5} className={`${TONE_CLASS[toneAt(k, s.tone)].fill} stroke-surface`} /></g>
            </svg>
            {s.label}
          </li>
        ))}
        {fc !== null && (
          <li className="flex items-center gap-2">
            <svg aria-hidden width={30} height={12} className="shrink-0"><line x1={0} x2={30} y1={6} y2={6} strokeWidth={2} strokeDasharray="5 4" className="stroke-neutral" /></svg>
            {forecastLabel} (dashed, shaded)
          </li>
        )}
        {hasBand && (
          <li className="flex items-center gap-2">
            <svg aria-hidden width={30} height={12} className="shrink-0"><rect width={30} height={12} className="fill-neutral" fillOpacity={0.2} /></svg>
            {bandLabel}
          </li>
        )}
      </ul>
      {hasHidden && <p className="t-small text-muted measure">{hiddenNote}</p>}
      {table}
    </div>
  );
}
