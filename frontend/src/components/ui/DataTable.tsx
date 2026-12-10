import type { ReactNode } from "react";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "./Button";
import { Skeleton } from "./States";
import { cn } from "@/lib/cn";

export interface Column<T> {
  key: string;
  header: string;
  cell: (row: T) => ReactNode;
  sortable?: boolean;
  className?: string;
  /** Hidden below the md breakpoint to keep mobile rows readable. */
  hideOnMobile?: boolean;
}

export function DataTable<T>({
  columns, rows, rowKey, loading, onRowClick, sort, onSortChange, caption, emptyText = "No records match.", scroll = true,
}: {
  columns: Column<T>[];
  rows: T[] | undefined;
  rowKey: (row: T) => string | number;
  loading?: boolean;
  /** A mouse shortcut only: a row is not focusable, so put a real link or button in a cell for the keyboard. */
  onRowClick?: (row: T) => void;
  sort?: { key: string; dir: "asc" | "desc" };
  onSortChange?: (key: string) => void;
  caption: string;
  emptyText?: string;
  /** Wrap in a sideways scroller. Off for a table that is only for screen readers: a clipped scroller there has no focusable content (axe scrollable-region-focusable). */
  scroll?: boolean;
}) {
  return (
    <div className={cn("rounded-md border border-line bg-surface", scroll && "overflow-x-auto")}>
      <table className="w-full border-collapse text-left">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line bg-sunken/60">
            {columns.map((c) => {
              const active = sort?.key === c.key;
              return (
                <th
                  key={c.key}
                  scope="col"
                  aria-sort={active ? (sort?.dir === "asc" ? "ascending" : "descending") : undefined}
                  className={cn("h-10 px-4 t-small font-[560] text-muted", c.hideOnMobile && "hidden md:table-cell", c.className)}
                >
                  {c.sortable && onSortChange ? (
                    <button onClick={() => onSortChange(c.key)} className="inline-flex items-center gap-1 hover:text-ink">
                      {c.header}
                      {active && (sort?.dir === "asc" ? <ArrowUp className="size-3.5" aria-hidden /> : <ArrowDown className="size-3.5" aria-hidden />)}
                    </button>
                  ) : (
                    c.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {loading &&
            Array.from({ length: 6 }, (_, i) => (
              <tr key={`s${i}`} className="border-b border-line last:border-0">
                {columns.map((c) => (
                  <td key={c.key} className={cn("h-12 px-4", c.hideOnMobile && "hidden md:table-cell")}>
                    <Skeleton className="h-3.5 w-3/4" />
                  </td>
                ))}
              </tr>
            ))}
          {!loading && rows?.length === 0 && (
            <tr>
              <td colSpan={columns.length} className="px-4 py-10 t-body text-muted">{emptyText}</td>
            </tr>
          )}
          {!loading &&
            rows?.map((row) => (
              <tr
                key={rowKey(row)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={cn(
                  "border-b border-line last:border-0",
                  onRowClick && "cursor-pointer transition-colors duration-[var(--dur-fast)] hover:bg-sunken/70",
                )}
              >
                {columns.map((c) => (
                  <td key={c.key} className={cn("h-12 px-4 t-body", c.hideOnMobile && "hidden md:table-cell", c.className)}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pagination({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (offset: number) => void }) {
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <nav aria-label="Pagination" className="flex items-center justify-between gap-4 pt-3">
      <p className="t-small text-muted tabular">
        {from}–{to} of {total}
      </p>
      <div className="flex gap-1">
        <Button variant="secondary" size="sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))} aria-label="Previous page">
          <ChevronLeft className="size-4" aria-hidden />
        </Button>
        <Button variant="secondary" size="sm" disabled={to >= total} onClick={() => onChange(offset + limit)} aria-label="Next page">
          <ChevronRight className="size-4" aria-hidden />
        </Button>
      </div>
    </nav>
  );
}
