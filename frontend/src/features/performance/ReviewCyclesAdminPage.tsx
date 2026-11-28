import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import type { Cycle } from "@/services/talent/performance";
import { CycleOverview, MoveCycleDialog, NewCycleDialog, NoCycles } from "./CycleParts";
import { CYCLE_HINT, CYCLE_STATUS, NEXT_STEP_LABEL, Status, formatDate, useCycles } from "./shared";

function CycleItem({ cycle, onMove }: { cycle: Cycle; onMove: (c: Cycle) => void }) {
  const next = cycle.next_status;
  return (
    <li className="enter grid gap-x-4 gap-y-2 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
      <div className="flex min-w-0 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 className="t-body font-[560]">{cycle.name}</h3>
          <Status map={CYCLE_STATUS} value={cycle.status} />
        </div>
        <p className="t-small text-muted">{CYCLE_HINT[cycle.status] ?? ""}</p>
        <p className="t-small text-muted tabular">
          {formatDate(cycle.period_start)} to {formatDate(cycle.period_end)}. Self reviews due {formatDate(cycle.self_due)}. Manager
          reviews due {formatDate(cycle.manager_due)}.
        </p>
      </div>
      {next && NEXT_STEP_LABEL[next] && (
        <Button variant="secondary" size="sm" aria-label={`${NEXT_STEP_LABEL[next]} for ${cycle.name}`} onClick={() => onMove(cycle)}>
          {NEXT_STEP_LABEL[next]}
        </Button>
      )}
    </li>
  );
}

/** /admin/review-cycles: HR opens, runs and releases review cycles. */
export function ReviewCyclesAdminPage() {
  const cycles = useCycles();
  const [creating, setCreating] = useState(false);
  const [movingId, setMovingId] = useState<number | null>(null);
  // Read the cycle from the live list, so a reload after a 409 shows the right next step.
  const moving = cycles.data?.find((c) => c.id === movingId);
  const next = moving?.next_status ?? null;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Review cycles"
        description="Open, run and release review cycles. A cycle only moves forward."
        actions={
          <Button onClick={() => setCreating(true)}>
            <Plus aria-hidden className="size-4" />
            New cycle
          </Button>
        }
      />
      {cycles.isPending && <Skeleton className="h-40 w-full" />}
      {cycles.isError && <ErrorState error={cycles.error} onRetry={() => void cycles.refetch()} />}
      {cycles.data?.length === 0 && <NoCycles />}
      {cycles.data && cycles.data.length > 0 && (
        <>
          <ul aria-label="Review cycles" className="divide-y divide-line rounded-md border border-line bg-surface">
            {cycles.data.map((c) => (
              <CycleItem key={c.id} cycle={c} onMove={(x) => setMovingId(x.id)} />
            ))}
          </ul>
          <CycleOverview cycles={cycles.data} />
        </>
      )}
      {creating && <NewCycleDialog onClose={() => setCreating(false)} />}
      {moving && next && NEXT_STEP_LABEL[next] && (
        <MoveCycleDialog
          key={moving.id}
          cycle={moving}
          nextLabel={NEXT_STEP_LABEL[next]}
          nextState={CYCLE_STATUS[next]?.label ?? next}
          onClose={() => setMovingId(null)}
        />
      )}
    </div>
  );
}
