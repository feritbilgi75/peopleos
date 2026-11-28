import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { ArrowLeft, CalendarCheck, FileSpreadsheet } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime } from "@/features/requests/labels";
import { payrollApi, type RunDetail, type RunPayslip } from "@/services/hr/payroll";
import { PayslipDialog } from "./PayslipDialog";
import { RUNS_KEY } from "./RunsPage";
import { DataNotice, Facts, RunStatusPill, errorMessage, formatPeriod, linkClass, money } from "./shared";

const runKey = (id: number) => ["payroll", "run", id] as const;

function PayslipTable({ run, onOpen }: { run: RunDetail; onOpen: (id: number) => void }) {
  const columns: Column<RunPayslip>[] = [
    {
      key: "employee",
      header: "Employee",
      cell: (s) => (
        <div className="min-w-0">
          <button type="button" className="truncate text-left font-[560] hover:text-accent" onClick={(e) => { e.stopPropagation(); onOpen(s.id); }}>
            {s.employee_name}
          </button>
          <p className="truncate t-small text-muted md:hidden">{s.employee_number}</p>
        </div>
      ),
    },
    { key: "number", header: "Number", cell: (s) => <span className="tabular text-muted">{s.employee_number}</span>, hideOnMobile: true },
    { key: "department", header: "Department", cell: (s) => s.department_name, hideOnMobile: true },
    { key: "gross", header: "Gross", cell: (s) => money(s.gross), className: "text-right tabular" },
    { key: "net", header: "Net", cell: (s) => money(s.net), className: "text-right tabular" },
    { key: "cost", header: "Employer cost", cell: (s) => money(s.employer_cost), className: "text-right tabular", hideOnMobile: true },
    { key: "bank", header: "Bank account", cell: (s) => <span className="tabular text-muted">{s.bank_last4 ? `**** ${s.bank_last4}` : "None on file"}</span>, hideOnMobile: true },
  ];
  return (
    <div className="enter">
      <DataTable
        caption="Payslips in this run"
        columns={columns}
        rows={run.payslips}
        rowKey={(s) => s.id}
        onRowClick={(s) => onOpen(s.id)}
        emptyText="Nothing calculated yet. Calculate the run to generate payslips."
      />
    </div>
  );
}

/** /payroll/runs/:id: totals, the payslips, and the calculate and approve actions. */
export function RunDetailPage() {
  const id = Number(useParams().id);
  const { user, can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [payslipId, setPayslipId] = useState<number | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [actionError, setActionError] = useState<string>();
  const q = useQuery({ queryKey: runKey(id), queryFn: () => payrollApi.run(id), enabled: Number.isInteger(id) });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: runKey(id) });
    qc.invalidateQueries({ queryKey: RUNS_KEY });
    qc.invalidateQueries({ queryKey: ["payroll", "report", id] });
  };
  const fail = (e: unknown, fallback: string) => {
    setConfirming(false);
    setActionError(errorMessage(e, fallback));
    refresh(); // a 409 usually means the run moved on; show its real state
  };
  const calculate = useMutation({
    mutationFn: () => payrollApi.calculate(id),
    onMutate: () => setActionError(undefined),
    onSuccess: (r) => {
      refresh();
      toast({ tone: "success", title: "Payroll calculated", body: `${r.employee_count} payslips. Another administrator can now approve it.` });
    },
    onError: (e) => fail(e, "The run was not calculated."),
  });
  const approve = useMutation({
    mutationFn: (version: number) => payrollApi.approve(id, version),
    onMutate: () => setActionError(undefined),
    onSuccess: () => {
      setConfirming(false);
      refresh();
      toast({ tone: "success", title: "Payroll approved", body: "The run is locked and payslips are visible to employees." });
    },
    onError: (e) => fail(e, "The run was not approved."),
  });

  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) {
    return (
      <div className="flex flex-col gap-4" aria-busy="true">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  const run = q.data;
  const label = formatPeriod(run.period);
  const calculatedByMe = run.calculated_by_user_id !== null && run.calculated_by_user_id === user?.id;
  const approvedByMe = run.approved_by_user_id !== null && run.approved_by_user_id === user?.id;
  const canCalculate = can("payroll:manage") && run.status !== "approved";
  const canApprove = can("payroll:approve") && run.status === "calculated";
  const stamp = (at: string | null, mine: boolean) => (at ? `${formatDateTime(at)}${mine ? ", by you" : ""}` : "Not yet");

  return (
    <div className="flex flex-col gap-6">
      <Link to="/payroll" className={`inline-flex w-fit items-center gap-1.5 t-small ${linkClass}`}>
        <ArrowLeft aria-hidden className="size-3.5" /> All payroll periods
      </Link>
      <PageHeader
        title={`Payroll, ${label}`}
        description={run.status === "approved" ? "Approved and locked." : "Calculate, review the payslips, then have another administrator approve."}
        actions={
          <>
            {canCalculate && (
              <Button variant={run.status === "draft" ? "primary" : "secondary"} loading={calculate.isPending} onClick={() => calculate.mutate()}>
                <CalendarCheck aria-hidden className="size-4" />
                {run.status === "draft" ? "Calculate" : "Recalculate"}
              </Button>
            )}
            {canApprove && (
              <Button disabled={calculatedByMe} aria-describedby={calculatedByMe ? "four-eyes" : undefined} onClick={() => setConfirming(true)}>
                Approve
              </Button>
            )}
            {run.status === "approved" && can("payroll:report") && (
              <Link
                to={`/payroll/runs/${run.id}/report`}
                className="inline-flex h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 t-body font-[550] hover:bg-sunken"
              >
                <FileSpreadsheet aria-hidden className="size-4" /> Statutory report
              </Link>
            )}
          </>
        }
      />
      {canApprove && calculatedByMe && (
        <p id="four-eyes" className="enter rounded-md bg-sunken px-3 py-2.5 t-small text-muted measure">
          You calculated this run, so you cannot approve it. Another administrator has to check and approve it (two people on every payroll run).
        </p>
      )}
      {actionError && <p role="alert" className="enter t-small text-danger measure">{actionError}</p>}

      <Facts
        items={[
          { label: "Status", value: <RunStatusPill status={run.status} /> },
          { label: "Employees", value: run.employee_count },
          { label: "Total gross", value: money(run.total_gross) },
          { label: "Total net", value: money(run.total_net) },
          { label: "Employer cost", value: money(run.total_employer_cost) },
          { label: "Calculated", value: stamp(run.calculated_at, calculatedByMe) },
          { label: "Approved", value: stamp(run.approved_at, approvedByMe) },
        ]}
      />

      <PayslipTable run={run} onOpen={setPayslipId} />
      <DataNotice text={run.data_notice} />

      {payslipId !== null && <PayslipDialog id={payslipId} onClose={() => setPayslipId(null)} />}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Approve payroll for ${label}?`}
        confirmLabel="Approve payroll"
        busy={approve.isPending}
        onConfirm={() => approve.mutate(run.version)}
        body={`Approval locks the run at version ${run.version}. ${run.employee_count} employees will see their payslip. It cannot be undone.`}
      />
    </div>
  );
}
