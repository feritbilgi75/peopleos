import { ScanSearch } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Page";
import { StatusPill } from "@/components/ui/StatusPill";
import type { Screening, ScreeningTerm } from "@/services/talent/recruiting";
import { FormMessage, Why, errorText, formatDateTime } from "./shared";

function Evidence({ t }: { t: ScreeningTerm }) {
  if (!t.matched) return <>Not in the CV text</>;
  return (
    <>
      {t.matched_on && t.matched_on.toLowerCase() !== t.label.toLowerCase() && <span className="block">Matched on “{t.matched_on}”</span>}
      {t.snippets.map((s) => <q key={s} className="block">{s}</q>)}
    </>
  );
}

function TermResult({ t }: { t: ScreeningTerm }) {
  if (t.matched) return <StatusPill tone="success">Found</StatusPill>;
  return t.required ? <StatusPill tone="warning">Missing, required</StatusPill> : <StatusPill tone="neutral">Not found</StatusPill>;
}

/**
 * The CV screening result with every reason behind the number: each term, its weight,
 * whether it was found, and the words around it. It is a reading aid for a person.
 */
export function ScreeningPanel({
  screening,
  canRun,
  running,
  error,
  onRun,
}: {
  screening: Screening | null;
  canRun: boolean;
  running: boolean;
  error: unknown;
  onRun: () => void;
}) {
  return (
    <Panel
      title="CV screening"
      description="A screening aid, not a decision. It counts matching words. A person decides every stage."
      actions={
        canRun ? (
          <Button variant="secondary" size="sm" loading={running} onClick={onRun}>
            <ScanSearch aria-hidden className="size-4" />
            {screening ? "Screen again" : "Run screening"}
          </Button>
        ) : undefined
      }
    >
      {error !== null && error !== undefined && <FormMessage>{errorText(error)}</FormMessage>}
      {!screening ? (
        <p className="t-body text-muted measure">Not screened yet. Run the screening to see how the CV matches the skills of this role.</p>
      ) : (
        <div className="enter flex flex-col gap-4">
          <div>
            <p className="t-heading tabular">{screening.score.toFixed(1)} of 100</p>
            <Why>
              Found terms carry {screening.matched_weight} of {screening.total_weight} weight. Computed {formatDateTime(screening.computed_at)} with rules {screening.rules_version}. The same CV and rules always give the same score.
            </Why>
          </div>
          {screening.note && <p role="status" className="t-body text-muted">{screening.note}</p>}
          {screening.missing_required.length > 0 && (
            <p role="status" className="rounded-md bg-warning-soft px-3 py-2 t-body text-warning">
              Required but not found: {screening.missing_required.join(", ")}. This is a note for the reader. It does not reject anyone.
            </p>
          )}
          <div className="overflow-x-auto rounded-md border border-line">
            <table className="w-full border-collapse text-left">
              <caption className="sr-only">Every term and whether the CV contains it</caption>
              <thead>
                <tr className="border-b border-line bg-sunken/60">
                  <th scope="col" className="h-9 px-3 t-small font-[560] text-muted">Term</th>
                  <th scope="col" className="h-9 px-3 t-small font-[560] text-muted">Weight</th>
                  <th scope="col" className="h-9 px-3 t-small font-[560] text-muted">Result</th>
                  <th scope="col" className="hidden h-9 px-3 t-small font-[560] text-muted md:table-cell">Where it appears</th>
                </tr>
              </thead>
              <tbody>
                {screening.terms.map((t) => (
                  <tr key={`${t.kind}-${t.label}`} className="border-b border-line align-top last:border-0">
                    <td className="px-3 py-2 t-body">
                      <span className="font-[520]">{t.label}</span>
                      <span className="block t-small text-muted">{t.kind === "skill" ? "Skill" : "Keyword"}</span>
                      <span className="mt-1 block t-small text-muted md:hidden"><Evidence t={t} /></span>
                    </td>
                    <td className="px-3 py-2 t-body tabular">{t.weight}</td>
                    <td className="px-3 py-2"><TermResult t={t} /></td>
                    <td className="hidden px-3 py-2 t-small text-muted md:table-cell">
                      <Evidence t={t} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Panel>
  );
}
