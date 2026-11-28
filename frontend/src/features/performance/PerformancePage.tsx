import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { performanceApi, type Goal } from "@/services/talent/performance";
import { CheckinDialog, EditGoalDialog, GoalFormDialog, HistoryDialog } from "./GoalDialogs";
import { GoalTree, KpiList, isTopLevelKpi, type GoalActions } from "./GoalTree";
import { CYCLE_HINT, CYCLE_STATUS, CycleSelect, Status, useCycles, useSelectedCycle } from "./shared";

const linkClass =
  "inline-flex h-9 items-center rounded-md border border-line-strong bg-surface px-4 t-body font-[550] transition-colors duration-[var(--dur-fast)] hover:bg-sunken";

/** What is open on top of the page: one dialog at a time. */
type Overlay =
  | { type: "add" }
  | { type: "checkin" | "edit" | "history"; goal: Goal }
  | null;

/** /performance: goals for a review cycle, as a tree, with check-ins. */
export function PerformancePage() {
  const { can, user } = useAuth();
  const [params, setParams] = useSearchParams();
  const [overlay, setOverlay] = useState<Overlay>(null);

  const chosen = params.get("cycle") ?? "";
  const employeeParam = params.get("employee");
  const employeeId = employeeParam && /^\d+$/.test(employeeParam) ? Number(employeeParam) : undefined;
  const lookingAtSomeoneElse = employeeId !== undefined && employeeId !== user?.employee_id;

  const cycles = useCycles();
  const cycle = useSelectedCycle(cycles.data, chosen);
  const tree = useQuery({
    queryKey: ["performance", "goals", cycle?.id ?? null, employeeId ?? null],
    queryFn: () => performanceApi.goalTree(cycle?.id as number, employeeId),
    enabled: cycle !== undefined,
  });

  const setCycle = (id: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set("cycle", id);
        return next;
      },
      { replace: true },
    );

  const nodes = tree.data?.nodes ?? [];
  const goalsOpen = (tree.data?.cycle ?? cycle)?.open_actions.includes("goals") ?? false;
  const canAdd = goalsOpen && !lookingAtSomeoneElse;
  const kpis = nodes.filter(isTopLevelKpi);
  const treeNodes = nodes.filter((n) => !isTopLevelKpi(n));
  const personName = nodes.find((n) => n.owner_kind === "person")?.owner_name;

  const actions: GoalActions = {
    onCheckin: (goal) => setOverlay({ type: "checkin", goal }),
    onEdit: (goal) => setOverlay({ type: "edit", goal }),
    onHistory: (goal) => setOverlay({ type: "history", goal }),
  };
  const close = () => setOverlay(null);
  const addButton = (
    <Button onClick={() => setOverlay({ type: "add" })}>
      <Plus aria-hidden className="size-4" />
      Add goal
    </Button>
  );

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Goals and reviews"
        description={
          lookingAtSomeoneElse ? `Goals of ${personName ?? "this person"}.` : "Your goals, check-ins and reviews."
        }
        actions={
          <nav aria-label="Performance pages" className="flex flex-wrap gap-2">
            {cycle && (
              <Link to={`/performance/reviews/${cycle.id}`} className={linkClass}>
                Your review
              </Link>
            )}
            {can("performance:review:team") && (
              <Link to="/performance/team" className={linkClass}>
                Team reviews
              </Link>
            )}
            <Link to="/performance/feedback" className={linkClass}>
              Feedback
            </Link>
          </nav>
        }
      />

      {cycles.isError && <ErrorState error={cycles.error} onRetry={() => void cycles.refetch()} />}
      {cycles.isPending && <Skeleton className="h-16 w-full" />}
      {cycles.data && cycles.data.length === 0 && (
        <EmptyState title="No review cycle yet">HR creates a review cycle before goals can be set.</EmptyState>
      )}

      {cycles.data && cycle && (
        <div className="enter flex flex-wrap items-end gap-x-4 gap-y-3">
          <CycleSelect cycles={cycles.data} value={chosen} onChange={setCycle} className="w-full sm:w-72" />
          <div className="flex min-w-0 basis-full flex-wrap items-center gap-x-3 gap-y-1 sm:basis-0 sm:flex-1 sm:pb-2">
            <Status map={CYCLE_STATUS} value={cycle.status} />
            <p className="t-small text-muted">{CYCLE_HINT[cycle.status]}</p>
          </div>
          {canAdd && nodes.length > 0 && addButton}
        </div>
      )}

      {tree.isError && <ErrorState error={tree.error} onRetry={() => void tree.refetch()} />}
      {cycle && tree.isPending && (
        <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading goals">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      )}

      {tree.data && nodes.length === 0 && (
        <EmptyState title="No goals yet" action={canAdd ? addButton : undefined}>
          {canAdd ? "Add an objective, a key result or a KPI to start." : "No goals were set in this cycle."}
        </EmptyState>
      )}

      {tree.data && treeNodes.length > 0 && (
        <section className="enter flex flex-col gap-3" aria-labelledby="goals-title">
          <h2 id="goals-title" className="t-heading">Goals</h2>
          <GoalTree nodes={treeNodes} actions={actions} label="Goal tree" />
        </section>
      )}

      {tree.data && kpis.length > 0 && (
        <section className="enter flex flex-col gap-3" aria-labelledby="kpis-title">
          <h2 id="kpis-title" className="t-heading">KPIs</h2>
          <KpiList nodes={kpis} actions={actions} />
        </section>
      )}

      {overlay?.type === "add" && cycle && (
        <GoalFormDialog cycleId={cycle.id} nodes={nodes} canManage={can("performance:manage")} onClose={close} />
      )}
      {overlay?.type === "checkin" && <CheckinDialog goal={overlay.goal} onClose={close} />}
      {overlay?.type === "edit" && <EditGoalDialog goal={overlay.goal} onClose={close} />}
      {overlay?.type === "history" && <HistoryDialog goal={overlay.goal} onClose={close} />}
    </div>
  );
}
