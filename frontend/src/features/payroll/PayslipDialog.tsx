import { useQuery } from "@tanstack/react-query";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { payrollApi, type Payslip } from "@/services/hr/payroll";
import { DataNotice, RunStatusPill, formatPeriod, money } from "./shared";

const GROUPS: { kind: string; title: string }[] = [
  { kind: "earning", title: "Earnings" },
  { kind: "deduction", title: "Deductions" },
  { kind: "employer", title: "Employer contributions, not taken from pay" },
];

function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-1.5">
      <dt className={strong ? "t-body font-[600]" : "t-body text-muted"}>{label}</dt>
      <dd className={strong ? "t-body shrink-0 font-[600] tabular" : "t-body shrink-0 tabular"}>{value}</dd>
    </div>
  );
}

function Body({ p }: { p: Payslip }) {
  return (
    <div className="enter flex flex-col gap-6">
      {p.run_status !== "approved" && (
        <div className="flex flex-wrap items-center gap-2">
          <RunStatusPill status={p.run_status} />
          <span className="t-small text-muted">Employees see this payslip only after the run is approved.</span>
        </div>
      )}
      {GROUPS.map((g) => {
        const lines = p.lines.filter((l) => l.kind === g.kind);
        if (lines.length === 0) return null;
        return (
          <section key={g.kind} aria-label={g.title}>
            <h3 className="t-small font-[600]">{g.title}</h3>
            <dl className="divide-y divide-line">
              {lines.map((l, i) => <Row key={`${l.code}-${i}`} label={l.label} value={money(l.amount)} />)}
            </dl>
          </section>
        );
      })}
      <section aria-label="Totals">
        <h3 className="t-small font-[600]">Totals</h3>
        <dl className="divide-y divide-line">
          <Row label="Gross pay" value={money(p.gross)} />
          <Row label="Taxable base" value={money(p.taxable_base)} />
          <Row label="Net pay" value={money(p.net)} strong />
          <Row label="Employer cost" value={money(p.employer_cost)} />
        </dl>
      </section>
      <p className="t-body">
        <span className="text-muted">Paid to </span>
        <span className="tabular">{p.bank_account ?? "no bank account on file"}</span>
      </p>
      <DataNotice text={p.data_notice} />
    </div>
  );
}

/** One payslip in a side sheet. The server decides who may open it (self or HR), not this component. */
export function PayslipDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["payroll", "payslip", id], queryFn: () => payrollApi.payslip(id) });
  const p = q.data;
  return (
    <Dialog
      side
      open
      onOpenChange={(o) => !o && onClose()}
      title={p ? `Payslip, ${formatPeriod(p.period)}` : "Payslip"}
      description={p ? `${p.employee_name}, ${p.employee_number}` : undefined}
    >
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {p && <Body p={p} />}
    </Dialog>
  );
}
