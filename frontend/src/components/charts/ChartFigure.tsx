import { useId, useState, type ReactNode } from "react";
import { Table2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { ChartContext } from "./shared";

/**
 * Wraps a chart in a figure: a caption, one sentence in plain words, an optional note under
 * the chart (the formula, in plain words), and a "Show as table" switch that swaps the picture
 * for the same numbers in a table. Also owns the loading and error states, so a page passes
 * `loading` / `error` and the chart itself only ever draws real data.
 */
export function ChartFigure({
  caption, summary, note, children, loading, error, onRetry, tableToggle = true, loadingHeight = 280,
}: {
  caption: string;
  summary: string;
  note?: ReactNode;
  children: ReactNode;
  loading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  tableToggle?: boolean;
  loadingHeight?: number;
}) {
  const [showTable, setShowTable] = useState(false);
  const uid = useId();
  const failed = error !== undefined && error !== null && error !== false;
  return (
    <figure aria-labelledby={`${uid}-c`} aria-describedby={`${uid}-s`} className="m-0 flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <figcaption className="min-w-0">
          <p id={`${uid}-c`} className="t-heading">{caption}</p>
          <p id={`${uid}-s`} className="t-small text-muted measure">{summary}</p>
        </figcaption>
        {tableToggle && !loading && !failed && (
          <Button variant="secondary" size="sm" aria-pressed={showTable} onClick={() => setShowTable((v) => !v)}>
            <Table2 aria-hidden className="size-4" /> Show as table
          </Button>
        )}
      </div>
      {loading ? <div style={{ height: loadingHeight }}><Skeleton className="h-full w-full" /></div> : failed ? <ErrorState error={error} onRetry={onRetry} /> : (
        <ChartContext.Provider value={{ showTable, inFigure: true }}>{children}</ChartContext.Provider>
      )}
      {loading && <span className="sr-only" role="status">Loading {caption}</span>}
      {note && !loading && !failed && <div className="t-small text-muted measure">{note}</div>}
    </figure>
  );
}
