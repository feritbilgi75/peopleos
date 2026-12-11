import { Link, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { analyticsApi, type OutputBreakdown, type OutputMeasure } from "@/services/analytics/analytics";
import { BarChart, ChartFigure, LineChart } from "@/components/charts";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { fmtAmount, fmtOutput, monthLabel } from "./format";

const NO_VALUE = "No value: nothing entered, or fewer than 5 people";

function trendSummary(m: OutputMeasure): string {
  const shown = m.trend.filter((p) => !p.suppressed && !p.no_data && p.value !== null);
  if (shown.length === 0) return `No month has an output per FTE figure: nothing was entered for ${m.measure.toLowerCase()}, or fewer than 5 people are behind it.`;
  const first = shown[0]!;
  const last = shown[shown.length - 1]!;
  const head = shown.length === 1
    ? `${m.measure} per FTE was ${fmtOutput(last.value!, m.unit)} in ${monthLabel(last.month, true)}.`
    : `${m.measure} per FTE went from ${fmtOutput(first.value!, m.unit)} in ${monthLabel(first.month, true)} to ${fmtOutput(last.value!, m.unit)} in ${monthLabel(last.month, true)}.`;
  const gaps = m.trend.length - shown.length;
  return gaps > 0 ? `${head} ${gaps} ${gaps === 1 ? "month has" : "months have"} no figure.` : head;
}

function breakdownSummary(b: OutputBreakdown): string {
  const shown = b.cells.filter((c) => !c.suppressed && !c.no_data && c.value !== null);
  if (shown.length === 0) return "No department has a figure this month: nothing was entered, or fewer than 5 people are behind it.";
  const sorted = [...shown].sort((a, c) => a.value! - c.value!);
  const lo = sorted[0]!;
  const hi = sorted[sorted.length - 1]!;
  const head = shown.length === 1
    ? `${hi.label} is at ${fmtOutput(hi.value!, b.unit)}.`
    : `Highest: ${hi.label} at ${fmtOutput(hi.value!, b.unit)}. Lowest: ${lo.label} at ${fmtOutput(lo.value!, b.unit)}.`;
  const rest = b.cells.length - shown.length;
  return rest > 0 ? `${head} ${rest} ${rest === 1 ? "department has" : "departments have"} no figure.` : head;
}

/** /analytics/indicators/output_per_fte?measure=... : the 24-month trend and the department bars of one measure. */
export function OutputDetail() {
  const [params] = useSearchParams();
  const measure = params.get("measure") ?? "";
  const department = params.get("department_id") ?? "";
  const month = params.get("month") ?? "";
  const list = useQuery({
    queryKey: ["analytics", "indicators", department, month, 24],
    queryFn: () => analyticsApi.indicators({ department_id: department ? Number(department) : undefined, month: month || undefined, trend_months: 24 }),
  });
  const parts = useQuery({
    queryKey: ["analytics", "breakdown", "output_per_fte", measure, month],
    queryFn: () => analyticsApi.outputBreakdown(measure, { month: month || undefined }),
    enabled: measure !== "" && !department,
  });
  const m = list.data?.output?.measures.find((x) => x.measure.toLowerCase() === measure.toLowerCase());
  const rest = new URLSearchParams(params);
  rest.delete("measure");
  const back = (
    <Link to={`/analytics${rest.toString() ? `?${rest.toString()}` : ""}`}
      className="inline-flex w-fit items-center gap-1.5 t-small text-accent hover:underline">
      <ArrowLeft aria-hidden className="size-4" /> All indicators
    </Link>
  );

  if (list.isPending) return <div className="flex flex-col gap-4"><Skeleton className="h-8 w-64" /><Skeleton className="h-72 w-full" /></div>;
  if (list.isError) return <div className="flex flex-col gap-4">{back}<ErrorState error={list.error} onRetry={() => list.refetch()} /></div>;
  if (!m) {
    return (
      <div className="flex flex-col gap-4">
        {back}
        <EmptyState title="No output data entered">{measure ? `There is no ${measure} output for this view.` : "Choose a measure from the indicator list."}</EmptyState>
      </div>
    );
  }

  const fmt = (n: number) => fmtAmount(n, m.unit);
  const summary = trendSummary(m);
  const formula = list.data!.output!.formula;
  const b = parts.data;
  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader title={`${m.measure} per FTE`}
        description={`${monthLabel(list.data!.month, true)}. Output HR entered, in ${m.unit}, divided by the month's FTE. Groups under ${list.data!.min_group_size} people are hidden.`} />
      <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Trend">
        <ChartFigure caption="Last 24 months" summary={summary} note={formula}>
          <LineChart title={`${m.measure} per FTE, last 24 months`} summary={summary} format={fmt}
            categories={m.trend.map((p) => monthLabel(p.month))}
            series={[{ id: "output", label: `${m.measure} per FTE`, values: m.trend.map((p) => (p.suppressed || p.no_data ? null : p.value)) }]}
            hiddenText={NO_VALUE} hiddenNote="Gaps in the line are months with no output entered, or hidden because fewer than 5 people are behind them." />
        </ChartFigure>
      </section>
      {!department && (
        <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Departments">
          <ChartFigure caption="By department" loading={parts.isPending} error={parts.error} onRetry={() => parts.refetch()}
            summary={b ? breakdownSummary(b) : "Loading the department figures."}
            note={b && <>{b.total.suppressed || b.total.no_data || b.total.value === null ? `${b.total.label}: ${b.total.no_data ? "no output entered" : "hidden"}.` : `${b.total.label}: ${fmtOutput(b.total.value, b.unit)}.`} A department with no figure either has no output entered or has fewer than 5 people behind it.</>}>
            {b && b.cells.every((c) => c.no_data) && (
              <p className="t-body text-muted measure">No department has output entered for {m.measure}, so there is no department breakdown. The figure above is the company-wide one.</p>
            )}
            {b && !b.cells.every((c) => c.no_data) && (
              <BarChart title={`${m.measure} per FTE by department`} summary={breakdownSummary(b)} format={fmt} categoryHeader="Department" valueHeader={`${m.measure} per FTE`}
                data={b.cells.map((c) => ({ id: String(c.department_id ?? c.label), label: c.label, value: c.suppressed || c.no_data ? null : c.value }))}
                hiddenText={NO_VALUE} hiddenNote="Departments written as no value have no output entered, or fewer than 5 people behind the number." />
            )}
          </ChartFigure>
        </section>
      )}
    </div>
  );
}
