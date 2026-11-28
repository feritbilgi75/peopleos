import { Link, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { analyticsApi } from "@/services/analytics/analytics";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { ApiError } from "@/services/api";
import { fmtOne } from "./format";
import { Guard, stagger } from "./shared";

const BAND: Record<string, { label: string; tone: Tone }> = {
  ready: { label: "Ready", tone: "success" },
  development: { label: "Ready with development", tone: "warning" },
};

const back = (
  <Link to="/analytics/skills" className="inline-flex w-fit items-center gap-1.5 t-small text-accent hover:underline">
    <ArrowLeft aria-hidden className="size-4" /> Skills intelligence
  </Link>
);

function Matches({ employeeId }: { employeeId: number }) {
  const q = useQuery({ queryKey: ["analytics", "skills", "matches", employeeId], queryFn: () => analyticsApi.employeeMatches(employeeId), retry: false });
  if (q.isPending) return <div className="flex flex-col gap-4">{back}<Skeleton className="h-8 w-64" /><Skeleton className="h-64 w-full" /></div>;
  if (q.isError) return <div className="flex flex-col gap-4">{back}<ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  const d = q.data;
  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader title={d.employee_name}
        description={<>{d.job_title}. The three roles that fit best, and what would close each gap. Scores are the same ones on <Link to="/talent" className="text-accent hover:underline">Talent decisions</Link>, where you can rank everyone for a role.</>} />
      {d.matches.length === 0 && <EmptyState title="No role fits yet">There are no active role profiles to match this person against.</EmptyState>}
      <ol className="flex flex-col gap-6">
        {d.matches.map((m, i) => {
          const band = BAND[m.band] ?? { label: "Not ready yet", tone: "neutral" as Tone };
          return (
            <li key={m.role_key} className="enter enter-stagger" style={stagger(i)}>
              <Panel title={m.title} description={m.explanation} actions={<div className="flex items-center gap-3"><span className="t-heading tabular">{fmtOne(m.score)}</span><StatusPill tone={band.tone}>{band.label}</StatusPill></div>}>
                <div className="overflow-x-auto rounded-md border border-line">
                  <table className="w-full border-collapse text-left">
                    <caption className="sr-only">How each required skill adds to the score for {m.title}</caption>
                    <thead>
                      <tr className="border-b border-line bg-sunken/60">
                        {["Skill", "Needed", "Has", "Points", "Gap"].map((h, k) => <th key={h} scope="col" className={`h-10 px-4 t-small font-[560] text-muted ${k > 0 ? "text-right" : ""}`}>{h}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {m.skills.map((s) => (
                        <tr key={s.skill_key} className="border-b border-line last:border-0">
                          <th scope="row" className="h-10 px-4 text-left t-body font-normal">{s.skill_name}</th>
                          <td className="px-4 text-right t-body tabular">{s.required}</td>
                          <td className="px-4 text-right t-body tabular">{s.actual}</td>
                          <td className="px-4 text-right t-body tabular">{fmtOne(s.points)} of {fmtOne(s.max_points)}</td>
                          <td className="px-4 text-right t-body tabular">{s.gap > 0 ? `${s.gap} ${s.gap === 1 ? "level" : "levels"} short` : "None"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="mt-4">
                  <h3 className="t-small font-[600]">Courses that close a gap</h3>
                  {m.courses.length === 0 ? <p className="t-small text-muted">No course in the catalogue closes a gap for this role.</p> : (
                    <ul className="mt-1 flex flex-col gap-1 t-small">
                      {m.courses.map((c) => <li key={`${c.course_key}-${c.skill_key}`}>{c.title}: {c.skill_name} to level {c.target_level}, {c.hours} {c.hours === 1 ? "hour" : "hours"}</li>)}
                    </ul>
                  )}
                </div>
              </Panel>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Employee() {
  const { id = "" } = useParams();
  const n = Number(id);
  if (!Number.isInteger(n) || n < 1) return <div className="flex flex-col gap-4">{back}<ErrorState error={new ApiError(404, "not_found", "This address does not point to a person.")} /></div>;
  return <Matches employeeId={n} />;
}

/** /analytics/skills/employees/:id (MODULE3_PLAN.md 3.4). */
export function EmployeeMatchesPage() {
  return (
    <Guard all={["talent:recommend"]}>
      <Employee />
    </Guard>
  );
}
