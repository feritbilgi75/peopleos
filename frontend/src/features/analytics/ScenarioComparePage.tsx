import { Link, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { analyticsApi, type Comparison } from "@/services/analytics/analytics";
import { BarChart, ChartFigure, LineChart } from "@/components/charts";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { fmtInt, fmtMoney, monthLabel, signed } from "./format";
import { Guard, Notice } from "./shared";

/** `ids` from the address: two to four different whole numbers, or null. */
export function parseIds(raw: string | null): number[] | null {
  if (!raw) return null;
  const ids = raw.split(",").map((s) => (/^\d+$/.test(s.trim()) ? Number(s) : NaN));
  if (ids.some(Number.isNaN) || new Set(ids).size !== ids.length || ids.length < 2 || ids.length > 4) return null;
  return ids;
}

const back = (
  <Link to="/analytics/scenarios" className="inline-flex w-fit items-center gap-1.5 t-small text-accent hover:underline">
    <ArrowLeft aria-hidden className="size-4" /> All scenarios
  </Link>
);

const money = (n: number) => signed(n, fmtMoney(Math.abs(n)));
const heads = (n: number) => signed(n, fmtInt(Math.abs(n)));

function Compared({ c }: { c: Comparison }) {
  const cols = c.columns;
  const months = (cols[0]?.series ?? []).map((p) => monthLabel(p.month));
  const rows: { label: string; cell: (i: number) => string }[] = [
    { label: "As of", cell: (i) => cols[i]!.as_of },
    { label: "Year-end headcount", cell: (i) => fmtInt(cols[i]!.headcount_end) },
    { label: "Headcount change", cell: (i) => heads(cols[i]!.headcount_delta) },
    { label: "Cost over 12 months", cell: (i) => fmtMoney(cols[i]!.cost_12_months) },
    { label: "Cost change", cell: (i) => money(cols[i]!.cost_delta) },
    { label: "Capacity hours over 12 months", cell: (i) => fmtInt(cols[i]!.capacity_12_months) },
    { label: "Capacity change", cell: (i) => heads(cols[i]!.capacity_delta) },
  ];
  const costSummary = `Cost change over 12 months: ${cols.map((x) => `${x.name} ${money(x.cost_delta)}`).join("; ")}.`;
  const headSummary = `Year-end headcount change: ${cols.map((x) => `${x.name} ${heads(x.headcount_delta)}`).join("; ")}.`;
  return (
    <div className="flex flex-col gap-6">
      {c.same_as_of
        ? <p className="t-small text-muted">All of these ran on the same data, as of {cols[0]?.as_of}.</p>
        : <Notice title="These ran on different dates">Each scenario uses the data of the day it was saved, so differences may come from the data and not only from the levers. Open one and save it again to bring it up to date.</Notice>}
      <div className="enter overflow-x-auto rounded-md border border-line bg-surface">
        <table className="w-full border-collapse text-left">
          <caption className="sr-only">Scenarios side by side</caption>
          <thead>
            <tr className="border-b border-line bg-sunken/60">
              <th scope="col" className="h-10 px-4 t-small font-[560] text-muted">Measure</th>
              {cols.map((x) => (
                <th key={x.id} scope="col" className="px-4 text-right t-small font-[560] text-ink">
                  <Link to={`/analytics/scenarios/${x.id}`} className="text-accent hover:underline">{x.name}</Link>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label} className="border-b border-line last:border-0">
                <th scope="row" className="h-11 px-4 t-body font-normal text-muted">{r.label}</th>
                {cols.map((x, i) => <td key={x.id} className="px-4 text-right t-body tabular">{r.cell(i)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Cost change">
          <ChartFigure caption="Cost change over 12 months" summary={costSummary}>
            <BarChart title="Cost change over 12 months" summary={costSummary} format={money} categoryHeader="Scenario" valueHeader="Cost change"
              data={cols.map((x) => ({ id: String(x.id), label: x.name, value: x.cost_delta }))} />
          </ChartFigure>
        </section>
        <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Headcount change">
          <ChartFigure caption="Year-end headcount change" summary={headSummary}>
            <BarChart title="Year-end headcount change" summary={headSummary} format={heads} categoryHeader="Scenario" valueHeader="Headcount change"
              data={cols.map((x) => ({ id: String(x.id), label: x.name, value: x.headcount_delta }))} />
          </ChartFigure>
        </section>
      </div>
      <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Monthly cost">
        <ChartFigure caption="Monthly cost, one line per scenario" summary={`Monthly cost for the next 12 months in ${cols.length} scenarios.`}>
          <LineChart title="Monthly cost by scenario" format={fmtMoney} categories={months}
            summary={`Monthly cost for the next 12 months in ${cols.length} scenarios.`}
            series={cols.map((x) => ({ id: String(x.id), label: x.name, values: x.series.map((p) => p.cost) }))} />
        </ChartFigure>
      </section>
    </div>
  );
}

function Compare() {
  const [params] = useSearchParams();
  const ids = parseIds(params.get("ids"));
  const q = useQuery({ queryKey: ["analytics", "compare", ids?.join(",")], queryFn: () => analyticsApi.compareScenarios(ids!), enabled: ids !== null });
  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader title="Compare scenarios" description="Two to four scenarios side by side: the same measures, one column each." />
      {ids === null && <EmptyState title="Choose two to four scenarios">Go back to the list and tick the scenarios you want to compare.</EmptyState>}
      {ids !== null && q.isPending && <div role="status"><span className="sr-only">Loading the comparison</span><Skeleton className="h-72 w-full" /></div>}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data && <Compared c={q.data} />}
    </div>
  );
}

/** /analytics/scenarios/compare?ids= (MODULE3_PLAN.md 3.5). */
export function ScenarioComparePage() {
  return (
    <Guard all={["analytics:read:all", "analytics:cost:read"]}>
      <Compare />
    </Guard>
  );
}
