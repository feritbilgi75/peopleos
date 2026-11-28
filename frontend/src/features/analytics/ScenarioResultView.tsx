import type { ScenarioResult } from "@/services/analytics/analytics";
import { ChartFigure, LineChart } from "@/components/charts";
import { Panel } from "@/components/ui/Page";
import { fmtInt, fmtMoney, HIDDEN_TEXT, monthLabel, signed } from "./format";
import { Notice, stagger } from "./shared";

/** "Cost +TRY 4,120,000 over 12 months; year-end headcount +18." Every figure comes from the result. */
export function scenarioSentence(r: ScenarioResult): string {
  const d = r.deltas;
  const cost = signed(d.cost_12_months, fmtMoney(Math.abs(d.cost_12_months)));
  const heads = signed(d.headcount_end, fmtInt(Math.abs(d.headcount_end)));
  const oneOffTotal = r.scenario.totals.one_off_total;
  const oneOff = oneOffTotal !== 0 ? ` Of the cost, ${fmtMoney(Math.abs(oneOffTotal))} is one-off (severance).` : "";
  return `Cost ${cost} over 12 months; year-end headcount ${heads}.${oneOff}`;
}

const REST: Record<string, string> = { hiring: "Hiring", restructuring: "Restructuring", compensation: "Pay raise" };

export function ScenarioResultView({ result: r }: { result: ScenarioResult }) {
  const months = r.baseline.series.map((p) => monthLabel(p.month));
  const sentence = scenarioSentence(r);
  const line = (pick: (p: ScenarioResult["baseline"]["series"][number]) => number) => [
    { id: "baseline", label: "Baseline", values: r.baseline.series.map(pick), tone: "neutral" as const },
    { id: "scenario", label: "Scenario", values: r.scenario.series.map(pick), tone: "ink" as const },
  ];
  const costLast = r.scenario.series[r.scenario.series.length - 1];
  return (
    <div className="flex flex-col gap-6">
      <p className="enter t-heading measure" data-testid="scenario-sentence">{sentence}</p>
      <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Cost chart">
        <ChartFigure caption="Monthly cost" summary={`Cost in ${monthLabel(costLast?.month ?? "", true)} is ${fmtMoney(costLast?.cost ?? 0)} in the scenario against ${fmtMoney(r.baseline.series[r.baseline.series.length - 1]?.cost ?? 0)} in the baseline.`}
          note="Cost includes any one-off severance in the month it falls.">
          <LineChart title="Monthly cost, baseline and scenario" format={fmtMoney} categories={months} series={line((p) => p.cost)}
            summary={`Monthly cost for the next 12 months, baseline against scenario. The scenario changes the 12-month cost by ${signed(r.deltas.cost_12_months, fmtMoney(Math.abs(r.deltas.cost_12_months)))}.`} />
        </ChartFigure>
      </section>
      <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Headcount chart">
        <ChartFigure caption="Headcount" summary={`Headcount starts at ${fmtInt(r.start.headcount)} and ends at ${fmtInt(r.scenario.totals.headcount_end)} in the scenario against ${fmtInt(r.baseline.totals.headcount_end)} in the baseline.`}
          note="The baseline lets people leave at each department's turnover rate and does not replace them.">
          <LineChart title="Headcount, baseline and scenario" format={(n) => n.toFixed(1)} categories={months} series={line((p) => p.headcount)}
            summary={`Headcount for the next 12 months, baseline against scenario. The scenario changes year-end headcount by ${signed(r.deltas.headcount_end, fmtInt(Math.abs(r.deltas.headcount_end)))}.`} />
        </ChartFigure>
      </section>
      <Panel title="By department" description={`Starting from today: ${fmtInt(r.start.headcount)} people, ${fmtMoney(r.start.monthly_cost)} a month.`}>
        <div className="overflow-x-auto rounded-md border border-line">
          <table className="w-full border-collapse text-left">
            <caption className="sr-only">Headcount and monthly cost at the end of the year, by department</caption>
            <thead>
              <tr className="border-b border-line bg-sunken/60">
                {["Department", "Today", "Year-end baseline", "Year-end scenario", "Monthly cost, scenario"].map((h, i) => (
                  <th key={h} scope="col" className={`h-10 px-4 t-small font-[560] text-muted ${i > 0 ? "text-right" : ""}`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {r.departments.map((d, i) => (
                <tr key={d.department_id} className="enter enter-stagger border-b border-line last:border-0" style={stagger(i)}>
                  <th scope="row" className="h-11 px-4 t-body font-normal">{d.name}</th>
                  {d.suppressed ? (
                    <td colSpan={4} className="px-4 t-small text-muted">{HIDDEN_TEXT}</td>
                  ) : (
                    <>
                      <td className="px-4 text-right t-body tabular">{fmtInt(d.start_headcount ?? 0)}</td>
                      <td className="px-4 text-right t-body tabular">{(d.baseline_end_headcount ?? 0).toFixed(1)}</td>
                      <td className="px-4 text-right t-body tabular">{(d.scenario_end_headcount ?? 0).toFixed(1)}</td>
                      <td className="px-4 text-right t-body tabular">{fmtMoney(d.scenario_end_cost ?? 0)}</td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      {r.warnings.length > 0 && (
        <Notice title="Check these">
          <ul className="list-disc pl-5">{r.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </Notice>
      )}
      {r.events.length > 0 && (
        <Panel title="What the scenario does">
          <ul className="flex flex-col gap-1 t-small">
            {r.events.map((e, i) => <li key={`${e.month}-${e.kind}-${i}`}>{monthLabel(e.month, true)}: {REST[e.kind] ?? e.kind}</li>)}
          </ul>
        </Panel>
      )}
      <Notice title="What this model assumes">
        <ul className="list-disc pl-5">{r.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
      </Notice>
    </div>
  );
}
