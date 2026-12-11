import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import {
  analyticsApi, type ForecastInput, type ForecastListItem, type ForecastView, type SavedForecast,
} from "@/services/analytics/analytics";
import { ChartFigure, LineChart } from "@/components/charts";
import { Button } from "@/components/ui/Button";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { fmtInt, fmtMoney, fmtOne, fmtPct, monthLabel, signed } from "./format";
import { DepartmentSelect, Guard, Notice, message, stagger, useDepartments } from "./shared";

const TARGETS = {
  headcount: { label: "Headcount", format: fmtOne },
  fte: { label: "Full-time equivalent", format: fmtOne },
  labour_cost: { label: "Labour cost per month", format: fmtMoney },
} as const;
type Target = keyof typeof TARGETS;

const METHODS = {
  auto: "Pick the better method",
  moving_average: "Moving average",
  holt: "Holt linear trend",
} as const;
const METHOD_NAME: Record<string, string> = { moving_average: "Moving average", holt: "Holt linear trend" };

interface Form { target: Target; department: string; horizon: string; method: keyof typeof METHODS; growth: string; raise: string; raiseMonth: string }
const DEFAULTS: Form = { target: "headcount", department: "", horizon: "12", method: "auto", growth: "0", raise: "0", raiseMonth: "1" };

/** The same limits the server enforces, so a typo is caught before the request. */
function validate(f: Form): Partial<Record<keyof Form, string>> {
  const e: Partial<Record<keyof Form, string>> = {};
  const horizon = Number(f.horizon);
  if (!Number.isInteger(horizon) || horizon < 1 || horizon > 24) e.horizon = "Use a whole number from 1 to 24.";
  const growth = Number(f.growth);
  if (f.growth.trim() === "" || Number.isNaN(growth) || growth < -50 || growth > 100) e.growth = "Use a number from -50 to 100.";
  const raise = Number(f.raise);
  if (f.raise.trim() === "" || Number.isNaN(raise) || raise < 0 || raise > 30) e.raise = "Use a number from 0 to 30.";
  const rm = Number(f.raiseMonth);
  if (!Number.isInteger(rm) || rm < 1 || (!e.horizon && rm > horizon)) e.raiseMonth = "Use a month inside the horizon.";
  return e;
}

const toInput = (f: Form): ForecastInput => ({
  target: f.target,
  department_id: f.department ? Number(f.department) : null,
  horizon: Number(f.horizon),
  method: f.method,
  growth_pct: Number(f.growth),
  raise_pct: Number(f.raise),
  raise_month: Number(f.raiseMonth),
});

/** The inputs a saved run was made with, as far as the saved record states them. */
const savedInput = (s: SavedForecast): ForecastInput => ({
  target: s.target as Target,
  department_id: s.department_id,
  horizon: s.horizon,
  method: s.requested_method as ForecastInput["method"],
  growth_pct: s.planning.growth_pct,
  raise_pct: 0,
  raise_month: 1,
});

function mapeLine(r: ForecastView): string {
  // The method that was used comes first.
  const parts = Object.entries(r.mape).sort(([a], [b]) => Number(b === r.method) - Number(a === r.method)).map(([k, v]) => `${METHOD_NAME[k] ?? k}${v.value === null ? ` has no error figure (${v.reason ?? "no usable months"})` : `, holdout MAPE ${fmtPct(v.value)}`}`);
  return parts.join(". ") + ".";
}

function ForecastResult({ run, title }: { run: ForecastView; title?: string }) {
  const t = TARGETS[run.target as Target] ?? { label: run.target, format: fmtOne };
  const hist = run.history;
  const fc = run.forecast;
  const categories = [...hist, ...fc].map((p) => monthLabel(p.month));
  const nulls = hist.map(() => null);
  const last = hist[hist.length - 1];
  const end = fc[fc.length - 1];
  const summary = last && end
    ? `${t.label} was ${t.format(last.value)} in ${monthLabel(last.month, true)}. It is forecast at ${t.format(end.value)} in ${monthLabel(end.month, true)}, with an approximate 95% range of ${t.format(end.lower)} to ${t.format(end.upper)}.`
    : `${t.label}: no months to show.`;
  const p = run.planning;
  const filled = hist.filter((h) => h.filled);
  const fitted = run.fit.alpha !== null && run.fit.beta !== null;
  const lowest = Object.entries(run.mape).filter(([, v]) => v.value !== null).sort((a, b) => a[1].value! - b[1].value!)[0];
  const rows = fc.map((f, i) => ({ month: f.month, hours: p.capacity_hours[i]?.hours, cost: p.personnel_cost?.[i]?.value }));
  return (
    <div className="flex flex-col gap-6">
      <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Forecast chart">
        {title && <p className="mb-3 t-small font-[600] text-ink">{title}</p>}
        <ChartFigure caption={`${t.label}: history and forecast`} summary={summary} note={run.interval_note}>
          <LineChart title={`${t.label}, history and forecast`} summary={summary} format={t.format} categories={categories}
            series={[{ id: run.target, label: t.label, values: [...hist.map((h) => h.value), ...fc.map((f) => f.value)], low: [...nulls, ...fc.map((f) => f.lower)], high: [...nulls, ...fc.map((f) => f.upper)] }]}
            forecastFrom={hist.length} forecastLabel="Forecast" bandLabel="Approximate 95% range" />
        </ChartFigure>
        {filled.length > 0 && (
          <p className="mt-3 t-small text-muted measure">
            {filled.length === 1 ? "One month was" : `${filled.length} months were`} filled in because no value was recorded: {filled.map((f) => monthLabel(f.month)).join(", ")}.
          </p>
        )}
      </section>

      <Panel title="How accurate was the method" description="Checked on the last months of history, which were hidden while the method was fitted.">
        <p className="t-body font-[560]" data-testid="mape-line">{mapeLine(run)}</p>
        <p className="mt-2 t-small text-muted measure">
          Used: {METHOD_NAME[run.method] ?? run.method}
          {run.requested_method === "auto" && lowest ? ", the one with the lower holdout error" : ""}. MAPE is the average miss as a percentage of the real value over {run.fit.holdout_months} months.
          A forecast from {run.fit.n_history} months of history. Typical one-month error is {fmtOne(run.fit.sigma)}.
        </p>
        <dl className="mt-3 grid gap-x-8 gap-y-2 t-small sm:grid-cols-2">
          <div>
            <dt className="font-[600]">Moving average</dt>
            <dd className="text-muted">The mean of the last three months, repeated for every month ahead.</dd>
          </div>
          <div>
            <dt className="font-[600]">Holt linear trend</dt>
            <dd className="text-muted">
              A smoothed level plus a smoothed trend, carried forward in a straight line.
              {fitted && ` Smoothing found on the history: level ${fmtOne(run.fit.alpha!)}, trend ${fmtOne(run.fit.beta!)}.`}
            </dd>
          </div>
        </dl>
      </Panel>

      <Panel title="Planning numbers" description={`Business objective: ${signed(p.growth_pct, fmtOne(Math.abs(p.growth_pct)))}% headcount growth over the horizon.`}>
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {[
            ["Forecast headcount at the end", fmtOne(p.forecast_headcount_end)],
            ["Required headcount", fmtOne(p.required_headcount)],
            ["Staffing gap", `${fmtOne(p.staffing_gap)} ${p.staffing_gap > 0 ? "(hires needed)" : p.staffing_gap < 0 ? "(above the objective)" : ""}`.trim()],
            ["Absence rate used for capacity", fmtPct(p.absenteeism_pct)],
          ].map(([k, v], i) => (
            <div key={k} className="enter enter-stagger" style={stagger(i)}>
              <dt className="t-small text-muted">{k}</dt>
              <dd className="t-heading tabular">{v}</dd>
            </div>
          ))}
        </dl>
        <div className="mt-4 overflow-x-auto rounded-md border border-line">
          <table className="w-full border-collapse text-left">
            <caption className="sr-only">Capacity and personnel cost for each forecast month</caption>
            <thead>
              <tr className="border-b border-line bg-sunken/60">
                <th scope="col" className="h-10 px-4 t-small font-[560] text-muted">Month</th>
                <th scope="col" className="h-10 px-4 text-right t-small font-[560] text-muted">Capacity hours</th>
                {p.personnel_cost && <th scope="col" className="h-10 px-4 text-right t-small font-[560] text-muted">Personnel cost</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.month} className="border-b border-line last:border-0">
                  <th scope="row" className="h-10 px-4 t-body font-normal">{monthLabel(r.month, true)}</th>
                  <td className="h-10 px-4 text-right t-body tabular">{r.hours === undefined ? "" : fmtInt(r.hours)}</td>
                  {p.personnel_cost && <td className="h-10 px-4 text-right t-body tabular">{r.cost === undefined ? "" : fmtMoney(r.cost)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {run.notes.length > 0 && <ul className="mt-3 flex flex-col gap-1 t-small text-muted">{run.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      </Panel>
      {run.data_label === "synthetic" && <Notice>Built from synthetic demo data. The numbers say nothing about a real company.</Notice>}
    </div>
  );
}

function SavedRuns({ onOpen, openingId }: { onOpen: (id: number) => void; openingId: number | null }) {
  const q = useQuery({ queryKey: ["analytics", "forecasts"], queryFn: analyticsApi.forecasts });
  const depts = useDepartments();
  const name = (id: number | null) => (id === null ? "Whole company" : (depts.data?.find((d) => d.id === id)?.name ?? `Department ${id}`));
  const best = (r: ForecastListItem) => {
    const m = r.mape[r.method];
    return m?.value == null ? "no error figure" : `MAPE ${fmtPct(m.value)}`;
  };
  return (
    <Panel title="Saved forecasts" description="Open one to see it again exactly as it was saved.">
      {q.isPending && <Skeleton className="h-20 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data?.length === 0 && <p className="t-small text-muted">Nothing saved yet. Preview a forecast, name it and save it.</p>}
      {q.data && q.data.length > 0 && (
        <ul className="flex flex-col divide-y divide-line">
          {q.data.map((r, i) => (
            <li key={r.id} className="enter enter-stagger flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0" style={stagger(i)}>
              <div className="min-w-0">
                <p className="truncate t-body font-[560]">{r.name}</p>
                <p className="t-small text-muted">
                  {TARGETS[r.target as Target]?.label ?? r.target}, {name(r.department_id)}, {r.horizon} months, {METHOD_NAME[r.method] ?? r.method}, {best(r)}
                </p>
              </div>
              <Button size="sm" variant="secondary" loading={openingId === r.id} onClick={() => onOpen(r.id)} aria-label={`Open ${r.name}`}>Open</Button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Forecast() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState<Form>(DEFAULTS);
  const [errors, setErrors] = useState<Partial<Record<keyof Form, string>>>({});
  const [run, setRun] = useState<{ view: ForecastView; input: ForecastInput; saved?: SavedForecast } | null>(null);
  const [name, setName] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);
  const [alreadyAs, setAlreadyAs] = useState<string | null>(null); // name of the run an identical save returned
  const [openingId, setOpeningId] = useState<number | null>(null);
  const costOk = can("analytics:cost:read");
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setForm((f) => ({ ...f, [k]: v }));

  const preview = useMutation({
    mutationFn: (input: ForecastInput) => analyticsApi.previewForecast(input),
    onSuccess: (view, input) => setRun({ view, input }),
  });
  const save = useMutation({
    mutationFn: ({ input, name }: { input: ForecastInput; name: string }) => analyticsApi.saveForecast({ ...input, name }),
    onMutate: () => setAlreadyAs(null),
    onSuccess: (saved) => {
      setAlreadyAs(saved.already_saved ? saved.name : null);
      qc.invalidateQueries({ queryKey: ["analytics", "forecasts"] });
      // The same forecast saved twice is one run (FR-FORECAST-009): say which one it is.
      toast(saved.already_saved
        ? { tone: "success", title: "Already saved", body: `This forecast is already saved as "${saved.name}".` }
        : { tone: "success", title: "Forecast saved", body: saved.name });
      setName("");
    },
    onError: (e) => toast({ tone: "error", title: "Not saved", body: message(e, "The forecast was not saved.") }),
  });
  const open = useMutation({
    mutationFn: (id: number) => analyticsApi.forecast(id),
    onMutate: (id) => setOpeningId(id),
    onSettled: () => setOpeningId(null),
    onSuccess: (saved) => setRun({ view: saved, input: savedInput(saved), saved }),
    onError: (e) => toast({ tone: "error", title: "Not opened", body: message(e, "The saved forecast did not load.") }),
  });

  // Show a first picture straight away, with the default inputs. The user can change them and preview again.
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    preview.mutate(toInput(DEFAULTS));
  }, [preview]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const found = validate(form);
    setErrors(found);
    if (Object.keys(found).length === 0) preview.mutate(toInput(form));
  };
  const saveRun = () => {
    if (!run) return;
    if (name.trim().length < 2) { setNameError("Give the forecast a name."); return; }
    setNameError(null);
    save.mutate({ input: run.input, name: name.trim() });
  };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Workforce forecast"
        description="Forecast headcount, capacity and personnel cost for the next months, and see how far the method missed on past data." />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
        <div className="flex flex-col gap-6">
          <Panel title="Forecast inputs">
            <form onSubmit={submit} noValidate className="flex flex-col gap-4" aria-label="Forecast inputs">
              <SelectField label="What to forecast" value={form.target} onChange={(e) => set("target", e.target.value as Target)}
                options={(Object.keys(TARGETS) as Target[]).filter((k) => k !== "labour_cost" || costOk).map((k) => ({ value: k, label: TARGETS[k].label }))} />
              <DepartmentSelect value={form.department} onChange={(v) => set("department", v)} />
              <div className="grid grid-cols-2 gap-3">
                <TextField label="Months ahead" type="number" inputMode="numeric" min={1} max={24} value={form.horizon} onChange={(e) => set("horizon", e.target.value)} error={errors.horizon} />
                <TextField label="Growth goal (%)" type="number" inputMode="decimal" min={-50} max={100} step="any" value={form.growth} onChange={(e) => set("growth", e.target.value)} error={errors.growth} />
              </div>
              <SelectField label="Method" value={form.method} onChange={(e) => set("method", e.target.value as Form["method"])}
                options={(Object.keys(METHODS) as (keyof typeof METHODS)[]).map((k) => ({ value: k, label: METHODS[k] }))} />
              {costOk && (
                <div className="grid grid-cols-2 gap-3">
                  <TextField label="Pay raise (%)" type="number" inputMode="decimal" min={0} max={30} step="any" value={form.raise} onChange={(e) => set("raise", e.target.value)} error={errors.raise} />
                  <TextField label="Raise starts in month" type="number" inputMode="numeric" min={1} max={24} value={form.raiseMonth} onChange={(e) => set("raiseMonth", e.target.value)} error={errors.raiseMonth} />
                </div>
              )}
              <Button type="submit" loading={preview.isPending}>Preview forecast</Button>
            </form>
          </Panel>
          {can("analytics:plan") ? (
            <Panel title="Save this forecast" description="Saves the inputs and result of the forecast on screen.">
              <div className="flex flex-col gap-3">
                <TextField label="Name" value={name} onChange={(e) => { setName(e.target.value); setNameError(null); }} error={nameError ?? undefined} maxLength={120} />
                <Button variant="secondary" disabled={!run || !!run.saved} loading={save.isPending} onClick={saveRun}>Save forecast</Button>
                {run?.saved && <p className="t-small text-muted">This is already a saved forecast.</p>}
                {alreadyAs && <p role="status" className="enter t-small text-muted">This forecast is already saved as "{alreadyAs}". No new run was added.</p>}
              </div>
            </Panel>
          ) : (
            <p className="t-small text-muted">Saving a forecast needs the planning permission.</p>
          )}
          <SavedRuns onOpen={(id) => open.mutate(id)} openingId={openingId} />
        </div>
        <div className="min-w-0" aria-live="polite">
          {preview.isPending && !run && <Skeleton className="h-96 w-full" />}
          {preview.isError && <ErrorState error={preview.error} onRetry={() => preview.mutate(preview.variables ?? toInput(DEFAULTS))} />}
          {!run && !preview.isPending && !preview.isError && <EmptyState title="Preview a forecast">Choose what to forecast and press Preview.</EmptyState>}
          {run && <ForecastResult run={run.view} title={run.saved ? `Saved forecast: ${run.saved.name}` : undefined} />}
        </div>
      </div>
    </div>
  );
}

/** /analytics/forecast (MODULE3_PLAN.md 3.2). */
export function ForecastPage() {
  return (
    <Guard all={["analytics:read:all"]}>
      <Forecast />
    </Guard>
  );
}
