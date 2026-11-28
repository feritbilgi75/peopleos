import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { performanceApi, type TeamReviewRow } from "@/services/talent/performance";
import {
  CYCLE_HINT,
  CYCLE_STATUS,
  CycleSelect,
  ProgressBar,
  REVIEW_STATUS,
  Status,
  formatPercent,
  useCycles,
  useSelectedCycle,
} from "./shared";

const linkClass = "text-accent hover:underline";

function ReviewRow({ row, cycleId }: { row: TeamReviewRow; cycleId: number }) {
  return (
    <li className="enter grid gap-x-4 gap-y-3 px-4 py-3 md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_auto_auto] md:items-center">
      <div className="min-w-0">
        <p className="t-body font-[560]">{row.employee_name}</p>
        <p className="t-small text-muted">{row.job_title}</p>
      </div>
      <div className="flex min-w-0 flex-col gap-1.5">
        <p className="t-small text-muted tabular">
          Goal progress <span className="text-ink">{formatPercent(row.goal_progress_pct)}</span>
        </p>
        <ProgressBar pct={row.goal_progress_pct} label={`Goal progress of ${row.employee_name}`} />
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
        <div className="flex items-center gap-2">
          <span className="t-small text-muted">Self review</span>
          <Status map={REVIEW_STATUS} value={row.self_status} />
        </div>
        <div className="flex items-center gap-2">
          <span className="t-small text-muted">Manager review</span>
          <Status map={REVIEW_STATUS} value={row.manager_status} />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 md:justify-end">
        <Link
          to={`/performance/reviews/${cycleId}?employee=${row.employee_id}`}
          aria-label={`${row.can_review ? "Review" : "Open"} ${row.employee_name}`}
          className={`t-small font-[550] ${linkClass}`}
        >
          {row.can_review ? "Review" : "Open"}
        </Link>
        <Link to={`/performance?cycle=${cycleId}&employee=${row.employee_id}`} aria-label={`Goals of ${row.employee_name}`} className={`t-small ${linkClass}`}>
          Goals
        </Link>
      </div>
    </li>
  );
}

/** /performance/team: where a manager sees who has written what in one cycle. */
export function TeamReviewsPage() {
  const [chosen, setChosen] = useState("");
  const cycles = useCycles();
  const cycle = useSelectedCycle(cycles.data, chosen);
  const team = useQuery({
    queryKey: ["performance", "team", cycle?.id],
    queryFn: () => performanceApi.teamReviews(cycle?.id as number),
    enabled: cycle !== undefined,
  });
  const rows = team.data?.rows;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Team reviews" description="Reviews you write for your reports, direct and indirect." />
      {cycles.isPending && <Skeleton className="h-48 w-full" />}
      {cycles.isError && <ErrorState error={cycles.error} onRetry={() => void cycles.refetch()} />}
      {cycles.data?.length === 0 && <EmptyState title="No review cycles yet">HR has not set up a review cycle.</EmptyState>}
      {cycles.data && cycle && (
        <>
          <div className="enter flex flex-wrap items-end gap-x-6 gap-y-3">
            <CycleSelect cycles={cycles.data} value={chosen} onChange={setChosen} />
            <div className="flex flex-col items-start gap-1.5 pb-1">
              <Status map={CYCLE_STATUS} value={cycle.status} />
              <p className="t-small text-muted">{CYCLE_HINT[cycle.status] ?? ""}</p>
            </div>
          </div>
          {team.isPending && <Skeleton className="h-48 w-full" />}
          {team.isError && <ErrorState error={team.error} onRetry={() => void team.refetch()} />}
          {rows?.length === 0 && <EmptyState title="No one reports to you">When people report to you, their reviews appear here.</EmptyState>}
          {rows && rows.length > 0 && (
            <ul className="enter divide-y divide-line rounded-md border border-line bg-surface" aria-label="Reviews of your team">
              {rows.map((r) => (
                <ReviewRow key={r.employee_id} row={r} cycleId={cycle.id} />
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
