import type { Analysis } from "@/services/api";
import { StatusPill } from "@/components/ui/StatusPill";

function Level({ value, required }: { value: number; required: number }) {
  return (
    <span className="inline-flex gap-1" role="img" aria-label={`Level ${value} of 5, ${required} required`}>
      {[1, 2, 3, 4, 5].map((n) => (
        <span key={n} className={`size-2.5 rounded-full ${n <= value ? "bg-accent" : n <= required ? "border border-accent bg-surface" : "bg-sunken"}`} />
      ))}
    </span>
  );
}

/** Per-skill points that add up to the score, so a reviewer can see why (FR-DECISION-001). */
export function ScoreBreakdown({ a }: { a: Analysis }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline gap-x-3">
        <span className="t-display tabular">{a.score.toFixed(1)}</span>
        <span className="t-small text-muted">of 100 for {a.role_title}</span>
      </div>
      <p className="t-small text-muted measure">{a.explanation}</p>
      <div className="overflow-x-auto">
        <table className="w-full text-left">
          <caption className="sr-only">Score by skill</caption>
          <thead>
            <tr className="border-b border-line t-small text-muted">
              <th scope="col" className="py-2 pr-3 font-[560]">Skill</th>
              <th scope="col" className="py-2 pr-3 font-[560]">Level</th>
              <th scope="col" className="py-2 pr-3 font-[560]">Weight</th>
              <th scope="col" className="py-2 text-right font-[560]">Points</th>
            </tr>
          </thead>
          <tbody>
            {a.breakdown.map((c) => (
              <tr key={c.skill_key} className="border-b border-line last:border-0">
                <td className="py-2 pr-3 t-small">
                  {c.skill_name}
                  {c.gap > 0 && <StatusPill tone="warning" className="ml-2">{c.gap} below</StatusPill>}
                </td>
                <td className="py-2 pr-3"><Level value={c.actual} required={c.required} /></td>
                <td className="py-2 pr-3 t-small tabular text-muted">{c.weight}</td>
                <td className="py-2 text-right t-small tabular">{c.points.toFixed(1)} <span className="text-subtle">/ {c.max_points.toFixed(1)}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="t-micro font-normal text-subtle">Filled dots: assessed level. Outlined dots: required level not yet reached. Only skills and levels are used; personal details are never inputs.</p>
      {a.courses.length > 0 && (
        <div>
          <p className="t-small font-[560]">Suggested training</p>
          <ul className="mt-1 flex flex-col gap-1">
            {a.courses.map((c) => (
              <li key={c.course_key} className="t-small">
                <span className="font-[560]">{c.title}</span> <span className="text-muted">({c.hours} h) closes the {c.skill_name.toLowerCase()} gap of {c.gap}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
