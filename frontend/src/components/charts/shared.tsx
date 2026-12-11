import { createContext, useContext, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/States";
import "./charts.css";

/** Set by ChartFigure. Charts read it to swap the picture for a visible table. */
export const ChartContext = createContext<{ showTable: boolean; inFigure: boolean }>({ showTable: false, inFigure: false });
export const useChartContext = () => useContext(ChartContext);

/**
 * Width of the box the chart lives in. The chart lays itself out in real pixels at this width
 * (so text stays 12 px on a 390 px phone) instead of shrinking a fixed viewBox.
 * Before the first measurement, and where ResizeObserver does not exist (jsdom), it is `fallback`.
 */
export function useChartWidth(fallback = 640) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const w = Math.floor(entries[0]?.contentRect.width ?? 0);
      if (w > 0) setWidth(w);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

export interface TableRow {
  key: string;
  cells: string[];
}

/** The text equivalent of a chart: always in the page for screen readers, visible when asked for. */
export function ChartTable({ caption, headers, rows }: { caption: string; headers: string[]; rows: TableRow[] }) {
  const { showTable } = useChartContext();
  const columns: Column<TableRow>[] = headers.map((h, i) => ({
    key: String(i),
    header: h,
    cell: (r) => r.cells[i] ?? "",
    className: i > 0 ? "tabular" : undefined,
  }));
  const table = <DataTable caption={caption} columns={columns} rows={rows} rowKey={(r) => r.key} scroll={showTable} />;
  return showTable ? table : <div className="sr-only">{table}</div>;
}

export function ChartEmpty({ title = "Nothing to chart yet", children }: { title?: string; children?: ReactNode }) {
  return <EmptyState title={title}>{children}</EmptyState>;
}

interface RovingOptions {
  onHover?: (i: number | null) => void;
  onFocusAt?: (i: number | null) => void;
}

/**
 * One tab stop for a row of data points, moved with the arrow keys, Home and End.
 * Hovering or focusing a point reports its index; leaving or blurring reports null.
 */
export function useRoving(count: number, { onHover, onFocusAt }: RovingOptions) {
  const els = useRef<(HTMLElement | null)[]>([]);
  const [stop, setStop] = useState(0);
  const current = Math.min(stop, Math.max(count - 1, 0));
  const itemProps = (i: number) => ({
    ref: (el: HTMLElement | null) => {
      els.current[i] = el;
    },
    tabIndex: i === current ? 0 : -1,
    onFocus: () => {
      setStop(i);
      onFocusAt?.(i);
    },
    onBlur: () => onFocusAt?.(null),
    onPointerEnter: () => onHover?.(i),
    onPointerLeave: () => onHover?.(null),
    onKeyDown: (e: KeyboardEvent) => {
      const to =
        e.key === "ArrowRight" || e.key === "ArrowDown" ? Math.min(i + 1, count - 1)
        : e.key === "ArrowLeft" || e.key === "ArrowUp" ? Math.max(i - 1, 0)
        : e.key === "Home" ? 0
        : e.key === "End" ? count - 1
        : null;
      if (to === null) return;
      e.preventDefault();
      els.current[to]?.focus();
    },
  });
  return itemProps;
}

export interface OverlayItem {
  key: string;
  left: number;
  top: number;
  width: number;
  height: number;
  label: string;
}

/**
 * Focus targets laid over the picture, one per data point (or per column of points). They are
 * real elements, so the keyboard and touch work, and they carry the readable value in place of
 * a tooltip. The svg underneath stays a single labelled image.
 */
export function ChartOverlay({ items, groupLabel, ...roving }: { items: OverlayItem[]; groupLabel: string } & RovingOptions) {
  const itemProps = useRoving(items.length, roving);
  return (
    <div role="group" aria-label={groupLabel} className="absolute inset-0">
      {items.map((it, i) => (
        <div
          key={it.key}
          role="img"
          aria-label={it.label}
          style={{ position: "absolute", left: it.left, top: it.top, width: it.width, height: it.height }}
          {...itemProps(i)}
        />
      ))}
    </div>
  );
}

/** The plain-words line under a chart that stands in for a tooltip. */
export function Readout({ text, hint }: { text: string | null; hint: string }) {
  return (
    <p aria-hidden className="min-h-[19px] t-small tabular text-muted">
      {text ?? hint}
    </p>
  );
}
