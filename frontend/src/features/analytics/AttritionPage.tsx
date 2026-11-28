import { useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import { analyticsApi, type Band, type ModelRun, type RiskSummary } from "@/services/analytics/analytics";
import { BarChart, ChartFigure } from "@/components/charts";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { ApiError } from "@/services/api";
import { BAND_LABEL, fmtOne, fmtProb, HIDDEN_TEXT } from "./format";
import { BandPill, DepartmentSelect, Guard, Notice, stagger, SyntheticNotice, useDepartments } from "./shared";

const num = (m: Record<string, unknown>, k: string) => (typeof m[k] === "number" ? (m[k] as number) : null);
const two = (n: number) => n.toFixed(2);
const pct = (n: number) => `${fmtOne(n * 100)}%`;

/** Metrics as a short table, not cards. Only figures the API sent are listed. */
function MetricsTable({ run }: { run: ModelRun }) {
  const rows: [string, string | null][] = [
    ["Test AUC", num(run.metrics, "auc") === null ? null : two(num(run.metrics, "auc")!)],
    ["Accuracy", num(run.metrics, "accuracy") === null ? null : pct(num(run.metrics, "accuracy")!)],
    ["Precision", num(run.metrics, "precision") === null ? null : pct(num(run.metrics, "precision")!)],
    ["Recall", num(run.metrics, "recall") === null ? null : pct(num(run.metrics, "recall")!)],
    ["F1", num(run.metrics, "f1") === null ? null : two(num(run.metrics, "f1")!)],
    ["Share who left in the test rows", num(run.metrics, "base_rate") === null ? null : pct(num(run.metrics, "base_rate")!)],
    ["Rows used to train and to test", `${run.n_train} and ${run.n_test}`],
  ];
  return (
    <div className="overflow-x-auto rounded-md border border-line">
      <table className="w-full border-collapse text-left">
        <caption className="sr-only">How well the model predicted on rows it had not seen</caption>
        <tbody>
          {rows.filter(([, v]) => v !== null).map(([k, v]) => (
            <tr key={k} className="border-b border-line last:border-0">
              <th scope="row" className="h-10 px-4 t-body font-normal text-muted">{k}</th>
              <td className="px-4 text-right t-body tabular">{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ModelCard({ run }: { run: ModelRun }) {
  const c = run.model_card;
  return (
    <Panel title="Model card" description={c.label}>
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <p className="t-body measure">{c.purpose}</p>
          <div>
            <h3 className="t-small font-[600]">Data it uses</h3>
            <ul className="mt-1 list-disc pl-5 t-small text-muted">{c.features.map((f) => <li key={f.key}>{f.label}</li>)}</ul>
          </div>
          <div>
            <h3 className="t-small font-[600]">Data it never uses</h3>
            <ul className="mt-1 list-disc pl-5 t-small text-muted">{c.excluded_data.map((f) => <li key={f}>{f}</li>)}</ul>
          </div>
          <div>
            <h3 className="t-small font-[600]">Limits</h3>
            <ul className="mt-1 list-disc pl-5 t-small text-muted">{c.limits.map((f) => <li key={f}>{f}</li>)}</ul>
          </div>
        </div>
        <MetricsTable run={run} />
      </div>
    </Panel>
  );
}

function Coefficients({ run }: { run: ModelRun }) {
  const cs = run.coefficients;
  const up = [...cs].sort((a, b) => b.coefficient - a.coefficient)[0];
  const down = [...cs].sort((a, b) => a.coefficient - b.coefficient)[0];
  const signedTwo = (n: number) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toFixed(2)}`;
  const summary = up && down
    ? `Largest push towards leaving: ${up.label} (${signedTwo(up.coefficient)}). Largest push towards staying: ${down.label} (${signedTwo(down.coefficient)}).`
    : "No coefficients.";
  return (
    <section className="enter rounded-md border border-line bg-surface p-5" aria-label="What moves the score">
      <ChartFigure caption="What moves the score" summary={summary}
        note="Each bar is the weight of one factor for a change of one standard deviation. Above zero raises the chance of leaving; below zero lowers it. A weight is not a cause.">
        <BarChart title="Weight of each factor in the model" summary={summary} format={signedTwo} categoryHeader="Factor" valueHeader="Weight"
          data={cs.map((c) => ({ id: c.feature, label: c.label, value: c.coefficient, tone: c.coefficient > 0 ? "warning" : "neutral" }))} />
      </ChartFigure>
    </section>
  );
}

function DepartmentRisk({ canManage }: { canManage: boolean }) {
  const q = useQuery({ queryKey: ["analytics", "attrition", "summary"], queryFn: analyticsApi.riskSummary, retry: false });
  const noModel = q.error instanceof ApiError && q.error.status === 409;
  const s: RiskSummary | undefined = q.data;
  const shown = s?.cells.filter((c) => !c.suppressed && c.mean_risk !== null) ?? [];
  const hidden = (s?.cells.length ?? 0) - shown.length;
  const top = [...shown].sort((a, b) => b.mean_risk! - a.mean_risk!)[0];
  const summary = s
    ? shown.length === 0
      ? "Every department is hidden because fewer than 5 people are behind it."
      : `${top!.label} has the highest average risk, at ${fmtProb(top!.mean_risk!)}.${hidden > 0 ? ` ${hidden} ${hidden === 1 ? "department is" : "departments are"} hidden.` : ""}`
    : "Loading the department summary.";

  if (noModel) {
    return (
      <EmptyState title="No model is active yet">
        Department risk appears once an HR admin trains and activates a model.
        {canManage && <> <Link to="/analytics/attrition/models" className="text-accent hover:underline">Open the models page</Link>.</>}
      </EmptyState>
    );
  }
  return (
    <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Risk by department">
      <ChartFigure caption="Average risk by department" loading={q.isPending} error={q.error} onRetry={() => q.refetch()} summary={summary}
        note={`Only groups of ${s?.min_group_size ?? 5} people or more are shown. A hidden department has too few people to show without pointing at someone.`}>
        {s && (
          <div className="flex flex-col gap-5">
            <BarChart title="Average risk by department" summary={summary} format={(n) => `${fmtOne(n)}%`} categoryHeader="Department" valueHeader="Average risk"
              data={s.cells.map((c) => ({ id: String(c.department_id ?? c.label), label: c.label, value: c.suppressed || c.mean_risk === null ? null : c.mean_risk * 100 }))}
              hiddenText={HIDDEN_TEXT} hiddenNote="Departments written as hidden have fewer than 5 people." />
            <div className="overflow-x-auto rounded-md border border-line">
              <table className="w-full border-collapse text-left">
                <caption className="sr-only">Average risk and high-risk share by department</caption>
                <thead>
                  <tr className="border-b border-line bg-sunken/60">
                    {["Department", "People", "Average risk", "In the high band"].map((h, i) => <th key={h} scope="col" className={`h-10 px-4 t-small font-[560] text-muted ${i > 0 ? "text-right" : ""}`}>{h}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {[s.total, ...s.cells].map((c, i) => (
                    <tr key={`${c.department_id}-${c.label}`} className="enter enter-stagger border-b border-line last:border-0" style={stagger(i)}>
                      <th scope="row" className="h-10 px-4 t-body font-normal">{c.label}</th>
                      {c.suppressed ? <td colSpan={3} className="px-4 t-small text-muted">{HIDDEN_TEXT}</td> : (
                        <>
                          <td className="px-4 text-right t-body tabular">{c.n ?? ""}</td>
                          <td className="px-4 text-right t-body tabular">{c.mean_risk === null ? "" : fmtProb(c.mean_risk)}</td>
                          <td className="px-4 text-right t-body tabular">{c.high_risk_share === null ? "" : fmtProb(c.high_risk_share)}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </ChartFigure>
    </section>
  );
}

const PAGE = 25;

/** Individual scores: only mounted for a role with attrition:read. Nobody else's page asks for them. */
function PeopleList() {
  const [department, setDepartment] = useState("");
  const [band, setBand] = useState<"" | Band>("");
  const [offset, setOffset] = useState(0);
  const depts = useDepartments();
  const q = useQuery({
    queryKey: ["analytics", "attrition", "scores", department, band, offset],
    queryFn: () => analyticsApi.riskScores({ department_id: department ? Number(department) : undefined, band: band || undefined, limit: PAGE, offset }),
    retry: false,
  });
  const noModel = q.error instanceof ApiError && q.error.status === 409;
  const deptName = (id: number | null) => (id === null ? "" : (depts.data?.find((d) => d.id === id)?.name ?? `Department ${id}`));
  const columns: Column<NonNullable<typeof q.data>["items"][number]>[] = [
    { key: "name", header: "Person", cell: (r) => <Link to={`/analytics/attrition/${r.employee_id}`} className="font-[560] text-accent hover:underline">{r.name}</Link> },
    { key: "dept", header: "Department", hideOnMobile: true, cell: (r) => deptName(r.department_id) },
    { key: "band", header: "Band", cell: (r) => <BandPill band={r.band} /> },
    { key: "p", header: "Score", className: "tabular", cell: (r) => fmtProb(r.probability) },
    { key: "factor", header: "Biggest factor", hideOnMobile: true, cell: (r) => (r.top_factor ? r.top_factor.label : "") },
  ];
  return (
    <Panel title="People with a score" description="For HR admins only. Every view is recorded. A score is never a reason to act on its own.">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-end gap-4">
          <DepartmentSelect value={department} onChange={(v) => { setDepartment(v); setOffset(0); }} allLabel="All departments" className="w-full sm:w-60" />
          <SelectField label="Band" value={band} placeholder="All bands" className="w-full sm:w-44" onChange={(e) => { setBand(e.target.value as "" | Band); setOffset(0); }}
            options={(["high", "medium", "low"] as const).map((b) => ({ value: b, label: BAND_LABEL[b]! }))} />
        </div>
        {q.isError && !noModel && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {noModel && <EmptyState title="No model is active yet">Scores appear once a model is activated.</EmptyState>}
        {!noModel && !q.isError && (
          <>
            {q.data && <p className="t-small text-muted measure">{q.data.human_decision}</p>}
            <DataTable caption="People with an attrition score" columns={columns} rows={q.data?.items} loading={q.isPending} rowKey={(r) => r.employee_id} emptyText="Nobody matches these filters." />
            {q.data && <Pagination total={q.data.total} limit={PAGE} offset={offset} onChange={setOffset} />}
          </>
        )}
      </div>
    </Panel>
  );
}

function Attrition() {
  const { can } = useAuth();
  const manage = can("attrition:model:manage");
  const models = useQuery({ queryKey: ["analytics", "attrition", "models"], queryFn: analyticsApi.models, enabled: manage });
  const active = models.data?.find((m) => m.status === "active");
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Attrition risk"
        description="Which groups may be more likely to see people leave. It supports a conversation; it never decides anything."
        actions={manage && <Link to="/analytics/attrition/models" className="inline-flex h-9 items-center rounded-md border border-line-strong bg-surface px-4 t-body font-[550] hover:bg-sunken">Train or activate a model</Link>} />
      <SyntheticNotice text={active?.notice} />
      {manage && models.isError && <ErrorState error={models.error} onRetry={() => models.refetch()} />}
      {manage && models.isPending && <Skeleton className="h-48 w-full" />}
      {manage && models.data && !active && <Notice title="No model is active">Train a model and activate it on the models page. Until then there are no scores.</Notice>}
      {active && <ModelCard run={active} />}
      {active && <Coefficients run={active} />}
      <DepartmentRisk canManage={manage} />
      {can("attrition:read") && <PeopleList />}
    </div>
  );
}

/** /analytics/attrition (MODULE3_PLAN.md 3.3). */
export function AttritionPage() {
  return (
    <Guard all={["analytics:read:all"]}>
      <Attrition />
    </Guard>
  );
}
