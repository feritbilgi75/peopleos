import { Link } from "react-router";
import type { OutputMeasure, OutputSection as Section } from "@/services/analytics/analytics";
import { Sparkline } from "@/components/charts";
import { fmtInt, fmtOutput, fmtOutputChange, HIDDEN_TEXT, monthLabel } from "./format";
import { Notice, stagger } from "./shared";

export const OUTPUT_KEY = "output_per_fte";

/** The detail page of one measure keeps the page's department and month and adds the measure. */
export const outputHref = (measure: string, search: string) => {
  const q = new URLSearchParams(search);
  q.set("measure", measure);
  return `/analytics/indicators/${OUTPUT_KEY}?${q.toString()}`;
};

function Value({ m }: { m: OutputMeasure }) {
  if (m.no_data) return <p className="t-small text-muted">No output data entered for this month.</p>;
  if (m.suppressed || m.value === null) return <p className="t-small text-muted">{HIDDEN_TEXT}</p>;
  return (
    <>
      <p className="t-heading tabular">{fmtOutput(m.value, m.unit)}</p>
      {m.n !== null && <p className="t-small text-muted tabular">n = {fmtInt(m.n)}</p>}
    </>
  );
}

function sinceText(m: OutputMeasure): string {
  const prev = m.previous_year;
  if (m.suppressed || m.no_data) return "";
  if (m.change !== null) return `${fmtOutputChange(m.change, m.unit)} since ${monthLabel(prev.month)}`;
  return prev.suppressed ? `${monthLabel(prev.month)} is hidden` : `No output entered for ${monthLabel(prev.month)}`;
}

function MeasureRow({ m, index, search }: { m: OutputMeasure; index: number; search: string }) {
  const trend = m.trend.map((p) => (p.suppressed || p.no_data ? null : p.value));
  return (
    <li className="enter enter-stagger flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3" style={stagger(index)}>
      <div className="min-w-0 basis-full sm:basis-64 sm:flex-1">
        <Link to={outputHref(m.measure, search)} className="t-body font-[560] text-accent hover:underline">
          {m.measure} per FTE
        </Link>
        <p className="t-small text-muted">Real output, entered by HR.</p>
      </div>
      <div className="w-52 shrink-0"><Value m={m} /></div>
      <p className="w-44 shrink-0 t-small text-muted tabular">{sinceText(m)}</p>
      <Sparkline values={trend} />
    </li>
  );
}

/**
 * Output per FTE: the one real productivity ratio (work output HR entered, divided by the month's FTE).
 * With nothing entered it says so and shows no number. Motion is the shared quiet entrance (.enter, a
 * soft and quick spring from motion.css) with the stagger of analytics.css: no durations of its own.
 */
export function OutputPerFte({ output, search, canEnter }: { output: Section; search: string; canEnter: boolean }) {
  return (
    <section aria-labelledby="output-heading" className="enter flex flex-col gap-3">
      <div>
        <h2 id="output-heading" className="t-heading">{output.label}</h2>
        <p className="t-small text-muted measure">
          Work output that HR entered, divided by the people working that month. This is productivity itself; the indicators below it only show effort and results.
        </p>
      </div>
      {output.has_data ? (
        <>
          <ul aria-label="Output per FTE" className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
            {output.measures.map((m, i) => <MeasureRow key={m.measure} m={m} index={i} search={search} />)}
          </ul>
          <p className="t-small text-muted measure">{output.formula}</p>
        </>
      ) : (
        <Notice title={output.message ?? "No output data entered"}>
          {canEnter ? "Use Enter output to add the first figures. Until then no productivity ratio is shown." : "HR has not entered any output yet, so no productivity ratio is shown."}
        </Notice>
      )}
    </section>
  );
}
