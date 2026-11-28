import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { cn } from "@/lib/cn";
import type { OrgDepartment } from "@/services/hr/org";
import { enterStep, visibleRows } from "./org-utils";

/**
 * Department tree following the WAI-ARIA tree pattern.
 * One tab stop (roving tabindex). Up/Down move, Right opens or enters, Left closes or goes to
 * the parent, Home/End jump, Enter or Space selects. The API sends rows depth first, so the
 * tree is a flat list with aria-level.
 */
export function DepartmentTree({
  nodes, selectedId, onSelect, label,
}: {
  nodes: OrgDepartment[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  label: string;
}) {
  const [collapsed, setCollapsed] = useState<ReadonlySet<number>>(new Set());
  const [focusId, setFocusId] = useState<number | null>(null);
  const refs = useRef(new Map<number, HTMLLIElement>());
  const rows = useMemo(() => visibleRows(nodes, collapsed), [nodes, collapsed]);
  const nested = nodes.some((n) => n.depth > 1); // no spacer for chevrons when nothing nests

  // The tab stop is the focused row, else the selected row, else the first row.
  const stop = rows.find((r) => r.node.id === (focusId ?? selectedId))?.node.id ?? rows[0]?.node.id;

  const toggle = (id: number, open: boolean) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (open) next.delete(id);
      else next.add(id);
      return next;
    });
  const moveTo = (index: number) => {
    const target = rows[Math.max(0, Math.min(index, rows.length - 1))];
    if (!target) return;
    setFocusId(target.node.id);
    refs.current.get(target.node.id)?.focus();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLLIElement>, index: number) => {
    const row = rows[index]!;
    switch (e.key) {
      case "ArrowDown": moveTo(index + 1); break;
      case "ArrowUp": moveTo(index - 1); break;
      case "Home": moveTo(0); break;
      case "End": moveTo(rows.length - 1); break;
      case "ArrowRight":
        if (row.hasChildren && !row.expanded) toggle(row.node.id, true);
        else if (row.hasChildren) moveTo(index + 1);
        break;
      case "ArrowLeft":
        if (row.hasChildren && row.expanded) toggle(row.node.id, false);
        else if (row.parentIndex >= 0) moveTo(row.parentIndex);
        break;
      case "Enter":
      case " ": onSelect(row.node.id); break;
      default: return;
    }
    e.preventDefault();
  };

  return (
    <ul role="tree" aria-label={label} className="flex flex-col gap-0.5">
      {rows.map((row, i) => {
        const n = row.node;
        const selected = n.id === selectedId;
        return (
          <li
            key={n.id}
            ref={(el) => {
              if (el) refs.current.set(n.id, el);
              else refs.current.delete(n.id);
            }}
            role="treeitem"
            aria-level={n.depth}
            aria-expanded={row.hasChildren ? row.expanded : undefined}
            aria-selected={selected}
            tabIndex={n.id === stop ? 0 : -1}
            onFocus={() => setFocusId(n.id)}
            onClick={() => onSelect(n.id)}
            onKeyDown={(e) => onKeyDown(e, i)}
            style={{ paddingInlineStart: `${(n.depth - 1) * 20 + 8}px`, ...enterStep(i) }}
            className={cn(
              "enter flex min-h-11 cursor-pointer items-center gap-2 rounded-md py-1.5 pr-3",
              "transition-colors duration-[var(--dur-fast)] hover:bg-sunken",
              selected && "bg-accent-soft hover:bg-accent-soft",
            )}
          >
            {row.hasChildren ? (
              <span
                aria-hidden
                onClick={(e) => { e.stopPropagation(); toggle(n.id, !row.expanded); }}
                className="grid size-6 shrink-0 place-items-center rounded-sm text-muted hover:bg-line"
              >
                {row.expanded ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
              </span>
            ) : (
              nested && <span aria-hidden className="size-6 shrink-0" />
            )}
            <span className="min-w-0 flex-1">
              <span className="block truncate t-body font-[550]">{n.name}</span>
              <span className="block truncate t-small text-muted">
                {n.head_name ? `Head: ${n.head_name}` : "No head set"}
              </span>
            </span>
            <span className="tabular shrink-0 t-small text-muted">
              {n.member_count} {n.member_count === 1 ? "person" : "people"}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
