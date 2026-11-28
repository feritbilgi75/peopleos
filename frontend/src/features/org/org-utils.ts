import type { CSSProperties } from "react";
import type { Tone } from "@/components/ui/StatusPill";
import type { OrgDepartment, PositionStatus } from "@/services/hr/org";

/** One visible row of the department tree. */
export interface TreeRow {
  node: OrgDepartment;
  hasChildren: boolean;
  expanded: boolean;
  /** Index of the parent row among the visible rows, or -1 at the top level. */
  parentIndex: number;
}

/**
 * Rows to show, given the API's depth-first order and the set of collapsed branches.
 * A row is hidden when any ancestor is collapsed.
 */
export function visibleRows(nodes: OrgDepartment[], collapsed: ReadonlySet<number>): TreeRow[] {
  const rows: TreeRow[] = [];
  const stack: { id: number; depth: number; index: number }[] = [];
  let hideBelow = Infinity;
  nodes.forEach((node, i) => {
    if (node.depth > hideBelow) return;
    hideBelow = Infinity;
    while (stack.length && stack[stack.length - 1]!.depth >= node.depth) stack.pop();
    const hasChildren = (nodes[i + 1]?.depth ?? 0) > node.depth;
    const isCollapsed = hasChildren && collapsed.has(node.id);
    rows.push({
      node,
      hasChildren,
      expanded: hasChildren && !isCollapsed,
      parentIndex: stack.length ? stack[stack.length - 1]!.index : -1,
    });
    stack.push({ id: node.id, depth: node.depth, index: rows.length - 1 });
    if (isCollapsed) hideBelow = node.depth;
  });
  return rows;
}

/** Ids of every department below `id` (not including `id`). */
export function descendantIds(nodes: OrgDepartment[], id: number): Set<number> {
  const out = new Set<number>();
  const start = nodes.findIndex((n) => n.id === id);
  if (start < 0) return out;
  const depth = nodes[start]!.depth;
  for (let i = start + 1; i < nodes.length && nodes[i]!.depth > depth; i++) out.add(nodes[i]!.id);
  return out;
}

/** FTE as people read it: 3 or 2.5, never 3.0. */
export const fte = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));

export const statusTone: Record<PositionStatus, Tone> = {
  active: "success",
  frozen: "warning",
  closed: "neutral",
};
export const statusLabel: Record<PositionStatus, string> = {
  active: "Active",
  frozen: "Frozen",
  closed: "Closed",
};

/** Indent for a nested option in a native select (non-breaking spaces survive in options). */
export const indentLabel = (depth: number, name: string) => `${"  ".repeat(Math.max(depth - 1, 0))}${name}`;

/**
 * Entrance stagger. The step is a fraction of the entrance spring's settle time
 * (--enter-time, computed from Feel.words("soft, quick") in motion.css), so it is
 * derived from the model and not chosen by hand. Capped so long lists do not drag.
 */
export function enterStep(index: number): CSSProperties {
  return { animationDelay: `calc(var(--enter-time) * 0.07 * ${Math.min(index, 8)})` };
}
