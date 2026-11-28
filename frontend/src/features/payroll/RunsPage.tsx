import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { payrollApi, type Run } from "@/services/hr/payroll";
import { DataNotice, PERIOD_PATTERN, RunStatusPill, errorMessage, formatPeriod, linkClass, money, nextPeriod } from "./shared";

export const RUNS_KEY = ["payroll", "runs"] as const;

function NewPeriodDialog({ latest, onClose }: { latest?: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [period, setPeriod] = useState(() => (latest ? nextPeriod(latest) : new Date().toISOString().slice(0, 7)));
  const [error, setError] = useState<string>();
  const create = useMutation({
    mutationFn: () => payrollApi.createRun(period),
    onSuccess: (run) => {
      qc.invalidateQueries({ queryKey: RUNS_KEY });
      toast({ tone: "success", title: `${formatPeriod(run.period)} created`, body: "Calculate it to generate payslips." });
      onClose();
      navigate(`/payroll/runs/${run.id}`);
    },
    onError: (e) => setError(errorMessage(e, "The period was not created.")),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!PERIOD_PATTERN.test(period)) return setError("Use the YYYY-MM format, for example 2026-12.");
    setError(undefined);
    create.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="New payroll period"
      description="A period is one month. You calculate it in the next step."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="new-period-form" loading={create.isPending}>Create period</Button>
        </>
      }
    >
      <form id="new-period-form" onSubmit={submit} noValidate>
        <TextField
          label="Period"
          hint="Year and month as YYYY-MM"
          value={period}
          onChange={(e) => { setPeriod(e.target.value.trim()); setError(undefined); }}
          error={error}
          inputMode="numeric"
          maxLength={7}
          autoComplete="off"
        />
      </form>
    </Dialog>
  );
}

/** /payroll: one row per monthly run. The server decides who may open it (payroll:read). */
export function RunsPage() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const runs = useQuery({ queryKey: RUNS_KEY, queryFn: payrollApi.runs });
  const latest = runs.data?.reduce<string | undefined>((m, r) => (m === undefined || r.period > m ? r.period : m), undefined);

  const columns: Column<Run>[] = [
    {
      key: "period",
      header: "Period",
      cell: (r) => (
        <Link to={`/payroll/runs/${r.id}`} onClick={(e) => e.stopPropagation()} className="font-[560] hover:text-accent">
          {formatPeriod(r.period)}
        </Link>
      ),
    },
    { key: "status", header: "Status", cell: (r) => <RunStatusPill status={r.status} /> },
    { key: "employees", header: "Employees", cell: (r) => r.employee_count, className: "text-right tabular", hideOnMobile: true },
    { key: "gross", header: "Total gross", cell: (r) => money(r.total_gross), className: "text-right tabular" },
    { key: "net", header: "Total net", cell: (r) => money(r.total_net), className: "text-right tabular", hideOnMobile: true },
    { key: "cost", header: "Employer cost", cell: (r) => money(r.total_employer_cost), className: "text-right tabular", hideOnMobile: true },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Payroll"
        description="Monthly payroll runs and their status. A run is calculated by one person and approved by another."
        actions={can("payroll:manage") && (
          <Button onClick={() => setCreating(true)}>
            <Plus aria-hidden className="size-4" /> New period
          </Button>
        )}
      />
      <nav aria-label="Payroll sections" className="flex flex-wrap gap-x-5 gap-y-1 t-body">
        <Link to="/payroll/benefits" className={linkClass}>Benefit plans</Link>
        {can("payroll:manage") && <Link to="/hr/bank-changes" className={linkClass}>Bank change requests</Link>}
      </nav>

      {runs.isError ? (
        <ErrorState error={runs.error} onRetry={() => runs.refetch()} />
      ) : (
        <div className={runs.data ? "enter" : undefined}>
          <DataTable
            caption="Payroll runs"
            columns={columns}
            rows={runs.data}
            rowKey={(r) => r.id}
            loading={runs.isPending}
            onRowClick={(r) => navigate(`/payroll/runs/${r.id}`)}
            emptyText={can("payroll:manage") ? "No payroll periods yet. Use New period to start the first one." : "No payroll periods yet."}
          />
        </div>
      )}
      <DataNotice text={runs.data?.[0]?.data_notice} />
      {creating && <NewPeriodDialog latest={latest} onClose={() => setCreating(false)} />}
    </div>
  );
}
