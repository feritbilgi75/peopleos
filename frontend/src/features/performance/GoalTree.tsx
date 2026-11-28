import { Check, History, Pencil } from "lucide-react";
import { Button } from "@/components/ui/Button";
import type { Goal } from "@/services/talent/performance";
import { GOAL_STATUS, KIND_LABEL, ProgressBar, Status, formatDate, formatPercent, formatValue } from "./shared";

export interface GoalActions {
  onCheckin: (goal: Goal) => void;
  onEdit: (goal: Goal) => void;
  onHistory: (goal: Goal) => void;
}

/** Top-level KPIs stand alone: they get their own list, not a place in the tree. */
export const isTopLevelKpi = (g: Goal) => g.kind === "kpi" && g.parent_goal_id === null;

/** How many levels a row sits in; the server counts from 1. */
const level = (g: Goal) => Math.max(0, Math.min(3, g.depth - 1));

export function hiddenNote(count: number): string {
  return count === 1 ? "1 goal of another person is not shown" : `${count} goals of other people are not shown`;
}

/**
 * What was measured, in words. In the tree: "12 of 20 hires, from 0".
 * In the flat KPI list: "From 0 to 20 hires, now 12". Objectives have no measure of their own.
 */
export function describeMeasure(g: Goal, flat = false): string {
  if (g.target === null) return "";
  const from = g.baseline === null ? "" : formatValue(g.baseline);
  if (flat) {
    const range = `From ${from || "0"} to ${formatValue(g.target, g.unit)}`;
    return g.current === null ? `${range}, not measured yet` : `${range}, now ${formatValue(g.current)}`;
  }
  const head =
    g.current === null ? `Target ${formatValue(g.target, g.unit)}` : `${formatValue(g.current)} of ${formatValue(g.target, g.unit)}`;
  return from ? `${head}, from ${from}` : head;
}

function GoalRow({ goal, actions, flat }: { goal: Goal; actions: GoalActions; flat?: boolean }) {
  const measure = describeMeasure(goal, flat);
  return (
    <li
      className="enter grid gap-x-4 gap-y-2 py-3 pr-4 sm:grid-cols-[minmax(0,1fr)_12rem_auto] sm:items-center"
      style={{ paddingLeft: `calc(1rem + ${flat ? 0 : level(goal)} * 1.5rem)` }}
    >
      <div className="min-w-0">
        <p className="t-small text-muted">{KIND_LABEL[goal.kind] ?? goal.kind}</p>
        <p className="t-body font-[560]">{goal.title}</p>
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 t-small text-muted">
          <span>{goal.owner_name}</span>
          {goal.due_on && <span>Due {formatDate(goal.due_on)}</span>}
          {goal.status !== "active" && <Status map={GOAL_STATUS} value={goal.status} />}
        </p>
        {measure && <p className="t-small tabular text-muted">{measure}</p>}
        {goal.hidden_children > 0 && <p className="t-small text-subtle">{hiddenNote(goal.hidden_children)}</p>}
      </div>
      <div className="flex flex-col gap-1">
        <p className="t-small tabular font-[560]">{formatPercent(goal.progress_pct)}</p>
        <ProgressBar pct={goal.progress_pct} label={goal.title} />
      </div>
      <div className="flex flex-wrap gap-1.5 sm:justify-end">
        {goal.can_checkin && (
          <Button variant="secondary" size="sm" aria-label={`Check in on ${goal.title}`} onClick={() => actions.onCheckin(goal)}>
            <Check aria-hidden className="size-4" />
            Check in
          </Button>
        )}
        {goal.can_edit && (
          <Button variant="ghost" size="sm" aria-label={`Edit ${goal.title}`} onClick={() => actions.onEdit(goal)}>
            <Pencil aria-hidden className="size-4" />
            Edit
          </Button>
        )}
        <Button variant="ghost" size="sm" aria-label={`History of ${goal.title}`} onClick={() => actions.onHistory(goal)}>
          <History aria-hidden className="size-4" />
          History
        </Button>
      </div>
    </li>
  );
}

/** The goal tree. `nodes` arrive depth first; each row is indented by its depth. */
export function GoalTree({ nodes, actions, label }: { nodes: Goal[]; actions: GoalActions; label: string }) {
  return (
    <ul className="divide-y divide-line rounded-md border border-line bg-surface" aria-label={label}>
      {nodes.map((g) => (
        <GoalRow key={g.id} goal={g} actions={actions} />
      ))}
    </ul>
  );
}

/** Standalone KPIs as a flat list: start, target, latest value and progress. */
export function KpiList({ nodes, actions }: { nodes: Goal[]; actions: GoalActions }) {
  return (
    <ul className="divide-y divide-line rounded-md border border-line bg-surface" aria-label="KPIs">
      {nodes.map((g) => (
        <GoalRow key={g.id} goal={g} actions={actions} flat />
      ))}
    </ul>
  );
}
