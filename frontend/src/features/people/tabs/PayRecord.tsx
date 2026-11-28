import { useState, type CSSProperties, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { DataNotice, formatPeriod, money } from "@/features/payroll/shared";
import { payrollApi, type Bonus, type Deduction, type PayChange } from "@/services/hr/payroll";
import { day } from "../format";
import { AddBonusDialog, AddDeductionDialog, ChangePayDialog, DEDUCTION_KIND, PAY_HISTORY_KEY, RemoveEntryDialog, type Removal } from "./PayDialogs";
import { decimalDifference } from "./payWrites";

/** Sections arrive one after the other: a fraction of the entrance time per section, as the charts do. */
const after = (i: number): CSSProperties => ({ animationDelay: `calc(var(--enter-time) * 0.125 * ${i})` });

function Section({ title, index, action, children }: { title: string; index: number; action?: ReactNode; children: ReactNode }) {
  return (
    <section aria-label={title} className="enter flex flex-col gap-3" style={after(index)}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="t-heading">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

/** "+TRY 120,000.00" for a raise, "-TRY 5,000.00" for a cut, and words when nothing moved. */
function Change({ row, older }: { row: PayChange; older?: PayChange }) {
  if (!older) return <span className="text-muted">First record</span>;
  const d = decimalDifference(row.annual_base, older.annual_base);
  if (d === null) return <span className="text-muted">—</span>;
  if (/^-?0\.00$/.test(d)) return <span className="text-muted">No change in base</span>;
  return <span className="tabular">{d.startsWith("-") ? "" : "+"}{money(d)}</span>;
}

/**
 * The pay record of one employee: how the base salary moved, and the bonuses and deductions that
 * go into the pay runs. The server decides who may read it; a refusal shows the ordinary notice.
 * `canWrite` only decides whether the buttons appear: every write is checked again by the server.
 */
export function PayRecord({ id, name, canWrite }: { id: number; name: string; canWrite: boolean }) {
  const [dialog, setDialog] = useState<"pay" | "bonus" | "deduction" | null>(null);
  const q = useQuery({ queryKey: PAY_HISTORY_KEY(id), queryFn: () => payrollApi.payHistory(id), retry: false });
  const [removing, setRemoving] = useState<Removal | null>(null);
  const close = () => setDialog(null);

  if (q.isPending) return <Skeleton className="h-40 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const { changes, bonuses, deductions, data_notice } = q.data;

  const history: Column<PayChange>[] = [
    {
      key: "from",
      header: "Effective from",
      cell: (c) => <span className="tabular">{day(c.effective_from)}</span>,
    },
    {
      key: "base",
      header: "Annual base",
      cell: (c) => {
        const older = changes[changes.indexOf(c) + 1];
        return (
          <div className="min-w-0">
            <span className="tabular font-[560]">{money(c.annual_base)}</span>
            <p className="t-small text-muted md:hidden"><Change row={c} older={older} /></p>
          </div>
        );
      },
      className: "text-right",
    },
    { key: "change", header: "Change", cell: (c) => <Change row={c} older={changes[changes.indexOf(c) + 1]} />, className: "text-right", hideOnMobile: true },
    { key: "grade", header: "Grade", cell: (c) => <span className="tabular">{c.pay_grade}</span>, hideOnMobile: true },
    { key: "reason", header: "Reason", cell: (c) => <span className="break-words">{c.reason}</span>, hideOnMobile: true },
    { key: "recorded", header: "Recorded", cell: (c) => <span className="tabular">{day(c.recorded_at)}</span>, hideOnMobile: true },
  ];

  const remove = (entry: Removal) => (
    <Button size="sm" variant="ghost" aria-label={`Remove ${entry.what}`} onClick={() => setRemoving(entry)}>Remove</Button>
  );

  const bonusColumns: Column<Bonus>[] = [
    { key: "period", header: "Paid in", cell: (b) => formatPeriod(b.period) },
    { key: "amount", header: "Amount", cell: (b) => <span className="tabular font-[560]">{money(b.amount)}</span>, className: "text-right" },
    { key: "reason", header: "Reason", cell: (b) => <span className="break-words">{b.reason}</span>, hideOnMobile: true },
    {
      key: "status",
      header: "Status",
      cell: (b) => <StatusPill tone={b.locked ? "success" : "neutral"}>{b.locked ? "In a pay run" : "Waiting for its run"}</StatusPill>,
    },
    ...(canWrite
      ? [{ key: "actions", header: "Actions", cell: (b: Bonus) => remove({ kind: "bonus", id: b.id, what: `bonus of ${money(b.amount)} for ${formatPeriod(b.period)}` }) }]
      : []),
  ];

  const deductionColumns: Column<Deduction>[] = [
    { key: "kind", header: "Kind", cell: (d) => <span className="font-[560]">{DEDUCTION_KIND[d.kind as keyof typeof DEDUCTION_KIND] ?? d.kind}</span> },
    { key: "amount", header: "Each month", cell: (d) => <span className="tabular">{money(d.monthly_amount)}</span>, className: "text-right" },
    { key: "from", header: "From", cell: (d) => formatPeriod(d.start_period), hideOnMobile: true },
    { key: "until", header: "Until", cell: (d) => (d.end_period ? formatPeriod(d.end_period) : <span className="text-muted">Ongoing</span>), hideOnMobile: true },
    ...(canWrite
      ? [{ key: "actions", header: "Actions", cell: (d: Deduction) => remove({ kind: "deduction", id: d.id, what: `${(DEDUCTION_KIND[d.kind as keyof typeof DEDUCTION_KIND] ?? d.kind).toLowerCase()} of ${money(d.monthly_amount)} a month from ${formatPeriod(d.start_period)}` }) }]
      : []),
  ];

  const add = (label: string, which: "pay" | "bonus" | "deduction") => (
    <Button variant="secondary" size="sm" onClick={() => setDialog(which)}>
      <Plus aria-hidden className="size-3.5" /> {label}
    </Button>
  );

  return (
    <div className="flex flex-col gap-7">
      <Section title="Pay history" index={0} action={canWrite && add("Change pay", "pay")}>
        <DataTable caption={`Pay history of ${name}`} columns={history} rows={changes} rowKey={(c) => c.id} emptyText="No pay changes are recorded yet." />
      </Section>
      <Section title="Bonuses" index={1} action={canWrite && add("Add bonus", "bonus")}>
        <DataTable caption={`Bonuses of ${name}`} columns={bonusColumns} rows={bonuses} rowKey={(b) => b.id} emptyText="No bonuses yet." />
      </Section>
      <Section title="Deductions" index={2} action={canWrite && add("Add deduction", "deduction")}>
        <DataTable caption={`Deductions of ${name}`} columns={deductionColumns} rows={deductions} rowKey={(d) => d.id} emptyText="No deductions yet." />
      </Section>
      <DataNotice text={data_notice} />
      {removing && <RemoveEntryDialog employeeId={id} name={name} entry={removing} onClose={() => setRemoving(null)} />}
      {dialog === "pay" && <ChangePayDialog employeeId={id} name={name} latest={changes[0]} onClose={close} />}
      {dialog === "bonus" && <AddBonusDialog employeeId={id} name={name} onClose={close} />}
      {dialog === "deduction" && <AddDeductionDialog employeeId={id} name={name} onClose={close} />}
    </div>
  );
}
