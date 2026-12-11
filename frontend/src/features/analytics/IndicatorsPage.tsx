import { useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import { analyticsApi, type Indicator } from "@/services/analytics/analytics";
import { Sparkline } from "@/components/charts";
import { SelectField } from "@/components/ui/Fields";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { fmtChange, fmtInt, fmtValue, HIDDEN_TEXT, monthLabel, recentMonths } from "./format";
import { OutputDialog } from "./OutputDialog";
import { OutputPerFte } from "./OutputSection";
import { DepartmentSelect, Guard, Notice, stagger } from "./shared";

const SCOPE_TEXT: Record<string, string> = {
  company: "the whole company",
  department: "one department",
  team: "your reporting tree",
};

function IndicatorRow({ ind, index, search }: { ind: Indicator; index: number; search: string }) {
  const trend = ind.trend.map((p) => (p.suppressed ? null : p.value));
  const prev = ind.previous_year;
  return (
    <li className="enter enter-stagger flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3" style={stagger(index)}>
      <div className="min-w-0 basis-full sm:basis-64 sm:flex-1">
        <Link to={`/analytics/indicators/${ind.key}${search}`} className="t-body font-[560] text-accent hover:underline">
          {ind.label}
        </Link>
        {ind.proxy && <p className="t-small text-muted">An indicator of effort and results, not output per person.</p>}
      </div>
      <div className="w-44 shrink-0">
        {ind.suppressed || ind.value === null ? (
          <p className="t-small text-muted">{HIDDEN_TEXT}</p>
        ) : (
          <p className="t-heading tabular">{fmtValue(ind.value, ind.unit)}</p>
        )}
        {!ind.suppressed && ind.n !== null && <p className="t-small text-muted tabular">n = {fmtInt(ind.n)}</p>}
      </div>
      <p className="w-44 shrink-0 t-small text-muted tabular">
        {ind.suppressed
          ? ""
          : ind.change !== null
            ? `${fmtChange(ind.change, ind.unit)} since ${monthLabel(prev.month)}`
            : prev.suppressed
              ? `${monthLabel(prev.month)} is hidden`
              : `No value for ${monthLabel(prev.month)}`}
      </p>
      <Sparkline values={trend} />
    </li>
  );
}

function Indicators() {
  const { can } = useAuth();
  const wide = can("analytics:read:all");
  const [department, setDepartment] = useState("");
  const [month, setMonth] = useState("");
  const [entering, setEntering] = useState(false);
  const q = useQuery({
    queryKey: ["analytics", "indicators", department, month],
    queryFn: () => analyticsApi.indicators({ department_id: department ? Number(department) : undefined, month: month || undefined }),
  });
  const canCost = can("analytics:cost:read");
  const canEnter = wide && can("analytics:plan");
  // The server leaves pay-based rows out for roles without cost access; this keeps them out of view even if one slipped in.
  const rows = (q.data?.indicators ?? []).filter((i) => canCost || i.unit !== "currency");
  const allHidden = rows.length > 0 && rows.every((i) => i.suppressed);
  const search = new URLSearchParams({ ...(department ? { department_id: department } : {}), ...(month ? { month } : {}) }).toString();

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Workforce indicators"
        description="Headcount, turnover, absence, hiring, cost and output per person. Any group under five people is hidden so no one can be picked out."
        actions={canEnter && <Button variant="secondary" onClick={() => setEntering(true)}>Enter output</Button>} />
      <div className="flex flex-wrap items-end gap-4">
        {wide && <DepartmentSelect value={department} onChange={setDepartment} className="w-full sm:w-60" />}
        <SelectField label="Month" value={month} onChange={(e) => setMonth(e.target.value)} placeholder="Latest month" className="w-full sm:w-52"
          options={recentMonths(24).map((m) => ({ value: m, label: monthLabel(m, true) }))} />
      </div>
      {q.isPending && (
        <div role="status" className="flex flex-col gap-2">
          <span className="sr-only">Loading indicators</span>
          {Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-14 w-full" />)}
        </div>
      )}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data && (
        <>
          <p className="t-small text-muted">
            {monthLabel(q.data.month, true)}, for {SCOPE_TEXT[q.data.scope.kind] ?? q.data.scope.kind}. Groups under {q.data.min_group_size} people are hidden.
          </p>
          {q.data.output && <OutputPerFte output={q.data.output} search={search} canEnter={canEnter} />}
          {rows.length === 0 ? (
            <EmptyState title="No indicators for this view">There is nothing to show for this month and scope yet.</EmptyState>
          ) : (
            <>
              {allHidden && <Notice title="Every value here is hidden">Fewer than {q.data.min_group_size} people are behind these numbers, so none of them is shown.</Notice>}
              <ul aria-label="Indicators" className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
                {rows.map((ind, i) => <IndicatorRow key={ind.key} ind={ind} index={i} search={search ? `?${search}` : ""} />)}
              </ul>
              {!canCost && <p className="t-small text-muted measure">Pay-based indicators are not shown for your role.</p>}
            </>
          )}
        </>
      )}
      {entering && (
        <OutputDialog defaultDepartment={department} onClose={() => setEntering(false)}
          known={(q.data?.output?.measures ?? []).map((m) => ({ measure: m.measure, unit: m.unit }))} />
      )}
    </div>
  );
}

/** /analytics (MODULE3_PLAN.md 3.1). */
export function IndicatorsPage() {
  return (
    <Guard any={["analytics:read:team", "analytics:read:all"]}>
      <Indicators />
    </Guard>
  );
}
