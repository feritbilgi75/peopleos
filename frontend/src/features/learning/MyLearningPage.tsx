import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { History, Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { learningApi, type EmployeeSkill, type Gap, type Step, type Suggestion } from "@/services/talent/learning";
import { AssessDialog } from "./AssessDialog";
import { KEY, LevelMeter, formatDate, useEnrol } from "./shared";

const SOURCE: Record<string, string> = {
  seed: "Imported",
  manager: "Manager",
  course: "Passed course",
  certification: "Certification",
  self: "You",
};
/** How the current level came about, as a phrase that reads on its own. */
const SET_BY: Record<string, string> = {
  seed: "Imported level",
  manager: "Set by your manager",
  course: "Set by a passed course",
  certification: "Set by a certification",
};

function SkillsSection({ employeeId }: { employeeId: number }) {
  const [rating, setRating] = useState(false);
  const [history, setHistory] = useState(false);
  const skills = useQuery({ queryKey: [...KEY, "skills", employeeId], queryFn: () => learningApi.employeeSkills(employeeId) });
  const columns: Column<EmployeeSkill>[] = [
    { key: "name", header: "Skill", cell: (s) => <div><p className="font-[550]">{s.name}</p><p className="t-small text-muted">{s.category}</p></div> },
    {
      key: "current",
      header: "Current level",
      cell: (s) => (
        <div>
          <LevelMeter value={s.current_level} label={s.current_level ? `Current level ${s.current_level} of 5` : "No current level"} />
          {s.current_source && (
            <p className="mt-0.5 t-small text-muted">
              {SET_BY[s.current_source] ?? s.current_source}
              {s.assessed_at ? `, ${formatDate(s.assessed_at)}` : ""}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "self",
      header: "Your own rating",
      hideOnMobile: true,
      cell: (s) =>
        s.self_level === null ? (
          <span className="text-muted">Not rated</span>
        ) : (
          <div>
            <LevelMeter value={s.self_level} label={`Your own rating ${s.self_level} of 5`} />
            <p className="mt-0.5 t-small text-muted">{formatDate(s.self_assessed_at)}</p>
          </div>
        ),
    },
  ];
  return (
    <section className="enter flex flex-col gap-3" aria-labelledby="skills-title">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="skills-title" className="t-heading">My skills</h2>
          <p className="t-small text-muted measure">The current level is what your manager and passed courses set. Your own rating sits beside it.</p>
        </div>
        <div className="flex gap-2">
          <Button variant="ghost" size="sm" onClick={() => setHistory(true)}><History aria-hidden className="size-4" />History</Button>
          <Button variant="secondary" size="sm" onClick={() => setRating(true)}><Plus aria-hidden className="size-4" />Rate a skill</Button>
        </div>
      </div>
      {skills.isError ? (
        <ErrorState error={skills.error} onRetry={() => void skills.refetch()} />
      ) : skills.data?.length === 0 ? (
        <EmptyState title="No skills on record yet">Rate a skill to start. Your manager can then confirm the level.</EmptyState>
      ) : (
        <DataTable caption="My skills" columns={columns} rows={skills.data} rowKey={(s) => s.skill_key} loading={skills.isPending} />
      )}
      <AssessDialog open={rating} onOpenChange={setRating} source="self" />
      <HistoryDialog employeeId={employeeId} open={history} onOpenChange={setHistory} />
    </section>
  );
}

function HistoryDialog({ employeeId, open, onOpenChange }: { employeeId: number; open: boolean; onOpenChange: (o: boolean) => void }) {
  const rows = useQuery({ queryKey: [...KEY, "assessments", employeeId], queryFn: () => learningApi.assessments(employeeId), enabled: open });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} side title="Assessment history" description="Every rating and level change, newest first.">
      {rows.isError && <ErrorState error={rows.error} />}
      {rows.isPending && <Skeleton className="h-24 w-full" />}
      {rows.data?.length === 0 && <p className="t-body text-muted">Nothing has been assessed yet.</p>}
      <ol className="flex flex-col divide-y divide-line">
        {rows.data?.map((a) => (
          <li key={a.id} className="py-3">
            <p className="t-body"><span className="font-[550]">{a.skill_name}</span>, level <span className="tabular">{a.level}</span> of 5</p>
            <p className="t-small text-muted">
              {SOURCE[a.source] ?? a.source}
              {a.assessor_name ? ` · ${a.assessor_name}` : ""} · {formatDate(a.assessed_at)}
            </p>
            {a.note && <p className="mt-1 t-small">{a.note}</p>}
          </li>
        ))}
      </ol>
    </Dialog>
  );
}

function StepChooser({ steps, value, onChange }: { steps: Step[]; value: number | undefined; onChange: (id: number | undefined) => void }) {
  return (
    <SelectField
      label="Career step"
      className="max-w-md"
      value={value === undefined ? "" : String(value)}
      onChange={(e) => onChange(e.target.value ? Number(e.target.value) : undefined)}
      placeholder={steps.length === 0 ? "No career steps yet" : "Choose a step"}
      options={steps.map((s) => ({ value: String(s.id), label: `${s.title} (${s.path_name})` }))}
    />
  );
}

function GapRows({ items }: { items: Gap[] }) {
  return (
    <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
      {items.map((g) => (
        <li key={g.skill_key} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 px-4 py-3">
          <div className="min-w-0">
            <p className="font-[550]">{g.skill_name}</p>
            <p className="t-small text-muted tabular">
              You are at level {g.current}. This step needs level {g.required}.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <LevelMeter value={g.current} required={g.required} label={`Level ${g.current}, needs ${g.required}`} />
            {g.gap === 0 ? <StatusPill tone="success">Met</StatusPill> : <StatusPill tone="warning">{g.gap} {g.gap === 1 ? "level" : "levels"} short</StatusPill>}
          </div>
        </li>
      ))}
    </ul>
  );
}

function SuggestionRow({ s }: { s: Suggestion }) {
  const enrol = useEnrol();
  return (
    <li className="enter flex flex-wrap items-start justify-between gap-4 px-4 py-3">
      <div className="min-w-0">
        <p className="font-[550]">{s.title}{s.hours ? <span className="tabular t-small text-muted"> · {s.hours} h</span> : null}</p>
        <p className="t-body text-muted measure">{s.reason}</p>
      </div>
      {s.kind === "course" && s.course_key ? (
        <Button size="sm" variant="secondary" loading={enrol.isPending} aria-label={`Enrol in ${s.title}`} onClick={() => enrol.mutate({ course_key: s.course_key as string })}>
          Enrol
        </Button>
      ) : (
        <Link to="/learning/certifications" className="t-small font-[550] text-accent hover:underline">View certification</Link>
      )}
    </li>
  );
}

function GapsAndSuggestions({ employeeId }: { employeeId: number }) {
  const [stepId, setStepId] = useState<number | undefined>(undefined);
  const steps = useQuery({ queryKey: [...KEY, "steps"], queryFn: learningApi.steps, staleTime: 60_000 });
  const gaps = useQuery({
    queryKey: [...KEY, "gaps", employeeId, stepId ?? "saved"],
    queryFn: () => learningApi.gaps(employeeId, stepId),
    placeholderData: keepPreviousData,
  });
  const recs = useQuery({
    queryKey: [...KEY, "recommendations", employeeId, stepId ?? "saved"],
    queryFn: () => learningApi.recommendations(employeeId, stepId),
    placeholderData: keepPreviousData,
  });
  const chosen = stepId ?? gaps.data?.step?.id;
  return (
    <>
      <section className="enter flex flex-col gap-3" aria-labelledby="gaps-title">
        <div>
          <h2 id="gaps-title" className="t-heading">Skill gaps</h2>
          <p className="t-small text-muted measure">
            Your current levels against the skills of one career step. A skill you have no level for counts as level 0.
          </p>
        </div>
        <StepChooser steps={steps.data ?? []} value={chosen} onChange={setStepId} />
        {gaps.isError && <ErrorState error={gaps.error} onRetry={() => void gaps.refetch()} />}
        {gaps.isPending && <Skeleton className="h-28 w-full" />}
        {gaps.data?.needs_target && (
          <EmptyState title="Choose a career step to see your gaps">
            {steps.data?.length === 0
              ? "No career steps exist yet. HR defines them with the career paths."
              : "We do not guess where you want to go. Pick the step you are aiming for."}
          </EmptyState>
        )}
        {gaps.data && !gaps.data.needs_target && (
          <>
            <p className="t-body tabular" aria-live="polite">
              {gaps.data.skills_met} of {gaps.data.skills_total} skills for <span className="font-[550]">{gaps.data.step?.title}</span> are met.
            </p>
            <GapRows items={gaps.data.items} />
          </>
        )}
      </section>

      {!gaps.data?.needs_target && (
        <section className="enter flex flex-col gap-3" aria-labelledby="suggest-title">
          <div>
            <h2 id="suggest-title" className="t-heading">Suggestions</h2>
            <p className="t-small text-muted measure">{recs.data?.advice ?? "Suggestions are advice. Enrolling is your decision."}</p>
          </div>
          {recs.isError && <ErrorState error={recs.error} onRetry={() => void recs.refetch()} />}
          {recs.isPending && <Skeleton className="h-24 w-full" />}
          {recs.data && recs.data.items.length === 0 && (
            <EmptyState title="Nothing to suggest right now">
              Either every gap is met, no active course closes a gap, or you are already enrolled or have passed it.
            </EmptyState>
          )}
          {recs.data && recs.data.items.length > 0 && (
            <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
              {recs.data.items.map((s) => <SuggestionRow key={`${s.kind}-${s.course_key ?? s.certification_id}`} s={s} />)}
            </ul>
          )}
        </section>
      )}
    </>
  );
}

/** /learning/me: your skills, your gaps against a career step, and suggestions with reasons. */
export function MyLearningPage() {
  const { user } = useAuth();
  const employeeId = user?.employee_id ?? null;
  return (
    <div className="flex flex-col gap-8">
      <PageHeader title="My learning" description="Your skill levels, the gaps to a career step and the courses that would close them." />
      {employeeId === null ? (
        <ErrorState error={new Error("No employee record")} />
      ) : (
        <>
          <SkillsSection employeeId={employeeId} />
          <GapsAndSuggestions employeeId={employeeId} />
        </>
      )}
    </div>
  );
}
