import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { ArrowRight } from "lucide-react";
import { useAuth } from "@/app/auth";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { timeApi } from "@/services/hr/time";
import { BalanceList, LedgerList } from "./LeaveViews";

export function MyLeavePage() {
  const { user } = useAuth();
  const employeeId = user?.employee_id ?? null;
  const thisYear = new Date().getUTCFullYear();
  const [year, setYear] = useState(thisYear);
  const q = useQuery({
    queryKey: ["time", "ledger", employeeId, year],
    queryFn: () => timeApi.ledger(employeeId as number, year),
    enabled: employeeId !== null,
  });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Leave"
        description="Your leave balances and every change behind them."
        actions={
          <Link to="/requests/new" className="inline-flex h-9 items-center gap-2 rounded-md border border-line-strong bg-surface px-4 t-body font-[550] hover:bg-sunken">
            Request leave
            <ArrowRight aria-hidden className="size-4" />
          </Link>
        }
      />
      <SelectField
        label="Year"
        className="max-w-40"
        value={String(year)}
        onChange={(e) => setYear(Number(e.target.value))}
        options={[thisYear - 1, thisYear, thisYear + 1].map((y) => ({ value: String(y), label: String(y) }))}
      />
      {employeeId === null && <ErrorState error={new Error("No employee record")} />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && employeeId !== null && (
        <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading your balances">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      )}
      {q.data && (
        <>
          <section className="flex flex-col gap-3" aria-labelledby="balances-title">
            <h2 id="balances-title" className="t-heading">Balances for {q.data.year}</h2>
            <BalanceList balances={q.data.balances} />
          </section>
          <section className="enter flex flex-col gap-3" aria-labelledby="ledger-title">
            <h2 id="ledger-title" className="t-heading">What changed</h2>
            <LedgerList entries={q.data.entries} />
          </section>
        </>
      )}
    </div>
  );
}
