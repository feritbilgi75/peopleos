import { Link, useParams, useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { analyticsApi, type BreakdownView, type Indicator } from "@/services/analytics/analytics";
import { BarChart, ChartFigure, LineChart } from "@/components/charts";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { fmtValue, HIDDEN_TEXT, monthLabel } from "./format";
import { OutputDetail } from "./OutputDetail";
import { OUTPUT_KEY } from "./OutputSection";
import { Guard } from "./shared";

function trendSummary(ind: Indicator): string {
  const shown = ind.trend.filter((p) => !p.suppressed && p.value !== null);
  const hidden = ind.trend.length - shown.length;
  if (shown.length === 0) return `Every month is hidden because fewer than 5 people are behind ${ind.label.toLowerCase()}.`;
  const first = shown[0]!;
  const last = shown[shown.length - 1]!;
  const head = shown.length === 1
    ? `${ind.label} was ${fmtValue(last.value!, ind.unit)} in ${monthLabel(last.month, true)}.`
    : `${ind.label} went from ${fmtValue(first.value!, ind.unit)} in ${monthLabel(first.month, true)} to ${fmtValue(last.value!, ind.unit)} in ${monthLabel(last.month, true)}.`;
  return hidden > 0 ? `${head} ${hidden} ${hidden === 1 ? "month is" : "months are"} hidden.` : head;
}

function breakdownSummary(b: BreakdownView, unit: string): string {
  const shown = b.cells.filter((c) => !c.suppressed && c.value !== null);
  const hidden = b.cells.length - shown.length;
  if (shown.length === 0) return "Every department is hidden because fewer than 5 people are behind it.";
  const sorted = [...shown].sort((a, c) => a.value! - c.value!);
  const lo = sorted[0]!;
  const hi = sorted[sorted.length - 1]!;
  const head = shown.length === 1
    ? `${hi.label} is at ${fmtValue(hi.value!, unit)}.`
    : `Highest: ${hi.label} at ${fmtValue(hi.value!, unit)}. Lowest: ${lo.label} at ${fmtValue(lo.value!, unit)}.`;
  return hidden > 0 ? `${head} ${hidden} ${hidden === 1 ? "department is" : "departments are"} hidden.` : head;
}

function IndicatorDetail() {
  const { key = "" } = useParams();
  const [params] = useSearchParams();
  const department = params.get("department_id") ?? "";
  const month = params.get("month") ?? "";
  const list = useQuery({
    queryKey: ["analytics", "indicators", department, month, 24],
    queryFn: () => analyticsApi.indicators({ department_id: department ? Number(department) : undefined, month: month || undefined, trend_months: 24 }),
  });
  const parts = useQuery({
    queryKey: ["analytics", "breakdown", key, month],
    queryFn: () => analyticsApi.breakdown(key, { month: month || undefined }),
  });
  const ind = list.data?.indicators.find((i) => i.key === key);
  const back = (
    <Link to={`/analytics${params.toString() ? `?${params.toString()}` : ""}`} className="inline-flex w-fit items-center gap-1.5 t-small text-accent hover:underline">
      <ArrowLeft aria-hidden className="size-4" /> All indicators
    </Link>
  );

  if (list.isPending) return <div className="flex flex-col gap-4"><Skeleton className="h-8 w-64" /><Skeleton className="h-72 w-full" /></div>;
  if (list.isError) return <div className="flex flex-col gap-4">{back}<ErrorState error={list.error} onRetry={() => list.refetch()} /></div>;
  if (!ind) {
    return (
      <div className="flex flex-col gap-4">
        {back}
        <EmptyState title="This indicator isn't available">It may not exist, or your role may not include pay-based numbers.</EmptyState>
      </div>
    );
  }

  const unit = ind.unit;
  const fmt = (n: number) => fmtValue(n, unit);
  const summary = trendSummary(ind);
  const note = <>{ind.formula}{ind.proxy && " It is an indicator of effort and results, not a measure of output. Output per FTE is the productivity measure."}</>;
  const b = parts.data;
  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader title={ind.label}
        description={`${monthLabel(list.data!.month, true)}. Groups under ${list.data!.min_group_size} people are hidden.`} />
      <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Trend">
        <ChartFigure caption="Last 24 months" summary={summary} note={note}>
          <LineChart title={`${ind.label}, last 24 months`} summary={summary} format={fmt}
            categories={ind.trend.map((p) => monthLabel(p.month))}
            series={[{ id: ind.key, label: ind.label, values: ind.trend.map((p) => (p.suppressed ? null : p.value)) }]}
            hiddenText={HIDDEN_TEXT} hiddenNote="Gaps in the line are months hidden because fewer than 5 people are behind them." />
        </ChartFigure>
      </section>
      <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Departments">
        <ChartFigure caption="By department" loading={parts.isPending} error={parts.error} onRetry={() => parts.refetch()}
          summary={b ? breakdownSummary(b, unit) : "Loading the department figures."}
          note={b && <>{b.total.suppressed || b.total.value === null ? `${b.total.label}: ${HIDDEN_TEXT.toLowerCase()}.` : `${b.total.label}: ${fmt(b.total.value)}.`} {ind.formula}</>}>
          {b && (
            <BarChart title={`${ind.label} by department`} summary={breakdownSummary(b, unit)} format={fmt} categoryHeader="Department" valueHeader={ind.label}
              data={b.cells.map((c) => ({ id: String(c.department_id ?? c.label), label: c.label, value: c.suppressed ? null : c.value }))}
              hiddenText={HIDDEN_TEXT} hiddenNote="Departments written as hidden have fewer than 5 people behind the number." />
          )}
        </ChartFigure>
      </section>
    </div>
  );
}

/** /analytics/indicators/:key (MODULE3_PLAN.md 3.1). */
export function IndicatorPage() {
  const { key = "" } = useParams();
  return (
    <Guard any={["analytics:read:team", "analytics:read:all"]}>
      {key === OUTPUT_KEY ? <OutputDetail /> : <IndicatorDetail />}
    </Guard>
  );
}
