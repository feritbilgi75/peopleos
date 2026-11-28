import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { PayslipDialog } from "@/features/payroll/PayslipDialog";
import { DataNotice, formatPeriod, money } from "@/features/payroll/shared";
import { payrollApi, type PayslipSummary } from "@/services/hr/payroll";

/** /me/payslips: your own payslips from approved runs. The server returns only yours. */
export function MyPayslipsPage() {
  const [open, setOpen] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["payroll", "my-payslips"], queryFn: payrollApi.myPayslips });

  const columns: Column<PayslipSummary>[] = [
    {
      key: "period",
      header: "Period",
      cell: (s) => (
        <button type="button" className="text-left font-[560] hover:text-accent" onClick={(e) => { e.stopPropagation(); setOpen(s.id); }}>
          {formatPeriod(s.period)}
        </button>
      ),
    },
    { key: "gross", header: "Gross", cell: (s) => money(s.gross), className: "text-right tabular" },
    { key: "net", header: "Net", cell: (s) => money(s.net), className: "text-right tabular" },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="My payslips" description="Your payslips from approved payroll runs. Only you and HR can see them." />
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data?.length === 0 && (
        <EmptyState title="No approved payslips yet">
          A payslip appears here once the payroll run for its month has been approved.
        </EmptyState>
      )}
      {q.data && q.data.length > 0 && (
        <div className="enter">
          <DataTable caption="My payslips" columns={columns} rows={q.data} rowKey={(s) => s.id} onRowClick={(s) => setOpen(s.id)} />
        </div>
      )}
      <DataNotice />
      {open !== null && <PayslipDialog id={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
