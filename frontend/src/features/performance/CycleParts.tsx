import { useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { ErrorState, EmptyState } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { performanceApi, type Cycle, type CycleStatus, type OverviewRow } from "@/services/talent/performance";
import { CycleSelect, FormMessage, REVIEW_STATUS, Status, errorText, useSelectedCycle } from "./shared";

export const OVERVIEW_PAGE = 25;
export const RELEASE_WARNING = "Ratings become final and employees can read their results. You cannot undo this.";

/** Opens a new cycle as a draft. The server checks the dates and says what is wrong. */
export function NewCycleDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [selfDue, setSelfDue] = useState("");
  const [managerDue, setManagerDue] = useState("");
  const create = useMutation({
    mutationFn: () =>
      performanceApi.createCycle({
        name: name.trim(),
        period_start: start,
        period_end: end,
        self_due: selfDue,
        manager_due: managerDue,
      }),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["performance"] });
      toast({ tone: "success", title: "Cycle created", body: `${c.name} is a draft. Open it when you are ready.` });
      onClose();
    },
  });
  const ready = name.trim().length >= 3 && !!start && !!end && !!selfDue && !!managerDue;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) create.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="New review cycle"
      description="The cycle starts as a draft. Nobody sees it until you open it."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="new-cycle-form" loading={create.isPending} disabled={!ready}>
            Create cycle
          </Button>
        </>
      }
    >
      <form id="new-cycle-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <TextField className="sm:col-span-2" label="Name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} hint="3 to 80 characters, for example 2027 annual review." />
        <TextField label="Period starts" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        <TextField label="Period ends" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
        <TextField label="Self reviews due" type="date" value={selfDue} onChange={(e) => setSelfDue(e.target.value)} />
        <TextField label="Manager reviews due" type="date" value={managerDue} onChange={(e) => setManagerDue(e.target.value)} />
        {create.isError && (
          <div className="sm:col-span-2">
            <FormMessage>{errorText(create.error)}</FormMessage>
          </div>
        )}
      </form>
    </Dialog>
  );
}

/** Asks before moving a cycle to its next phase. Releasing is final, so it says so plainly. */
export function MoveCycleDialog({
  cycle,
  nextLabel,
  nextState,
  onClose,
}: {
  cycle: Cycle;
  nextLabel: string;
  nextState: string;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const release = cycle.next_status === "released";
  const move = useMutation({
    mutationFn: () => performanceApi.setCycleStatus(cycle.id, cycle.next_status as CycleStatus),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["performance"] });
      toast({ tone: "success", title: release ? "Results released" : "Cycle moved", body: `${cycle.name} is now: ${nextState}.` });
      onClose();
    },
    // The phase may have changed under us (409): reload so the next step is right.
    onError: () => void qc.invalidateQueries({ queryKey: ["performance", "cycles"] }),
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={release ? `Release results for ${cycle.name}?` : `Move ${cycle.name} forward?`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant={release ? "danger" : "primary"} loading={move.isPending} onClick={() => move.mutate()}>
            {release ? "Release results" : nextLabel}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 t-body text-muted">
        <p>{release ? RELEASE_WARNING : `${cycle.name} moves to "${nextState}". Phases only move forward.`}</p>
        {move.isError && <FormMessage>{errorText(move.error)}</FormMessage>}
      </div>
    </Dialog>
  );
}

const rating = (v: number | null) =>
  v === null ? (
    <span className="text-muted">
      –<span className="sr-only">No rating yet</span>
    </span>
  ) : (
    <span className="tabular">{v} of 5</span>
  );

/** HR view of one cycle: who has written what, with a way into each review. */
export function CycleOverview({ cycles }: { cycles: Cycle[] }) {
  const [chosen, setChosen] = useState("");
  const [department, setDepartment] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const cycle = useSelectedCycle(cycles, chosen);
  const departments = useQuery({ queryKey: ["performance", "departments"], queryFn: api.departments, staleTime: 5 * 60_000 });
  const q = useQuery({
    queryKey: ["performance", "overview", cycle?.id, department, search.trim(), offset],
    queryFn: () =>
      performanceApi.reviewOverview((cycle as Cycle).id, {
        department_id: department ? Number(department) : undefined,
        q: search.trim() || undefined,
        limit: OVERVIEW_PAGE,
        offset,
      }),
    enabled: !!cycle,
    placeholderData: keepPreviousData,
  });
  const reset = () => setOffset(0);
  const columns: Column<OverviewRow>[] = [
    {
      key: "person",
      header: "Person",
      cell: (r) => (
        <div className="min-w-0">
          <p className="font-[560]">{r.employee_name}</p>
          <p className="t-small text-muted">{r.job_title}</p>
        </div>
      ),
    },
    { key: "dept", header: "Department", hideOnMobile: true, cell: (r) => r.department_name },
    { key: "self", header: "Self review", hideOnMobile: true, cell: (r) => <Status map={REVIEW_STATUS} value={r.self_status} /> },
    { key: "manager", header: "Manager review", cell: (r) => <Status map={REVIEW_STATUS} value={r.manager_status} /> },
    { key: "mgr-rating", header: "Manager rating", hideOnMobile: true, cell: (r) => rating(r.manager_overall) },
    { key: "calibrated", header: "Calibrated", hideOnMobile: true, cell: (r) => rating(r.calibrated_overall) },
    { key: "final", header: "Released", hideOnMobile: true, cell: (r) => rating(r.final_overall) },
    {
      key: "open",
      header: "Review",
      cell: (r) => {
        const calibrate = r.can_calibrate;
        return (
          <Link
            to={`/performance/reviews/${(cycle as Cycle).id}?employee=${r.employee_id}`}
            aria-label={`${calibrate ? "Calibrate" : "Open review of"} ${r.employee_name}`}
            className="t-small font-[550] text-accent hover:underline"
          >
            {calibrate ? "Calibrate" : "Open"}
          </Link>
        );
      },
    },
  ];
  return (
    <section aria-label="Reviews in this cycle" className="enter flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="t-heading">People in a cycle</h2>
        <p className="t-small text-muted">Who has written a review, and the ratings so far. Ratings are out of 5.</p>
      </div>
      <div className="grid items-start gap-4 sm:grid-cols-3">
        <CycleSelect
          cycles={cycles}
          value={chosen}
          onChange={(v) => {
            setChosen(v);
            reset();
          }}
          className="max-w-none"
        />
        <SelectField
          label="Department"
          value={department}
          onChange={(e) => {
            setDepartment(e.target.value);
            reset();
          }}
          placeholder="All departments"
          options={(departments.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))}
        />
        <TextField
          label="Search by name"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            reset();
          }}
          placeholder="Type a name"
          autoComplete="off"
        />
      </div>
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {!q.isError && (
        <>
          <DataTable
            caption={`Reviews in ${cycle?.name ?? "the cycle"}`}
            columns={columns}
            rows={q.data?.items}
            rowKey={(r) => r.employee_id}
            loading={q.isPending}
            emptyText="No one matches these filters."
          />
          {q.data && q.data.total > 0 && <Pagination total={q.data.total} limit={OVERVIEW_PAGE} offset={q.data.offset} onChange={setOffset} />}
        </>
      )}
    </section>
  );
}

export function NoCycles() {
  return <EmptyState title="No review cycles yet">Create the first cycle. It starts as a draft that nobody sees.</EmptyState>;
}
