import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { learningApi, type Enrolment, type TeamGap, type TeamMember } from "@/services/talent/learning";
import { AssessDialog } from "./AssessDialog";
import { EnrolmentStatus, KEY, LevelMeter, errorText, formatDate, useEnrol } from "./shared";

function EnrolmentRow({ e }: { e: Enrolment }) {
  const qc = useQueryClient();
  const toast = useToast();
  const done = useMutation({
    mutationFn: (outcome: "pass" | "fail") => learningApi.complete(e.id, outcome),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast(
        r.outcome === "pass"
          ? { tone: "success", title: "Marked as passed", body: "A passed course can raise the skill level." }
          : { tone: "success", title: "Marked as not passed", body: "The skill level stays the same." },
      );
    },
    onError: (err) => toast({ tone: "error", title: "Could not complete", body: errorText(err) }),
  });
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0">
        <p className="font-[550]">{e.course_title}</p>
        <p className="t-small text-muted">{e.skill_name} · enrolled {formatDate(e.enrolled_at)}</p>
      </div>
      {e.status === "enrolled" ? (
        <span className="inline-flex gap-2">
          <Button size="sm" variant="secondary" loading={done.isPending} aria-label={`Mark ${e.course_title} as passed`} onClick={() => done.mutate("pass")}>Passed</Button>
          <Button size="sm" variant="ghost" disabled={done.isPending} aria-label={`Mark ${e.course_title} as not passed`} onClick={() => done.mutate("fail")}>Not passed</Button>
        </span>
      ) : (
        <EnrolmentStatus enrolment={e} />
      )}
    </li>
  );
}

function MemberSheet({ member, onClose }: { member: TeamMember; onClose: () => void }) {
  const [assessing, setAssessing] = useState(false);
  const [course, setCourse] = useState("");
  const enrol = useEnrol(member.employee_id);
  const skills = useQuery({ queryKey: [...KEY, "skills", member.employee_id], queryFn: () => learningApi.employeeSkills(member.employee_id) });
  const enrolments = useQuery({ queryKey: [...KEY, "enrolments", member.employee_id], queryFn: () => learningApi.enrolments(member.employee_id) });
  const courses = useQuery({ queryKey: [...KEY, "courses", "", ""], queryFn: () => learningApi.courses(), staleTime: 60_000 });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side title={member.name} description={member.job_title}>
      <div className="flex flex-col gap-6">
        <section aria-labelledby="m-skills" className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-3">
            <h3 id="m-skills" className="t-heading">Skills</h3>
            <Button size="sm" variant="secondary" onClick={() => setAssessing(true)}><Plus aria-hidden className="size-4" />Assess a skill</Button>
          </div>
          {skills.isError && <ErrorState error={skills.error} />}
          {skills.isPending && <Skeleton className="h-16 w-full" />}
          {skills.data?.length === 0 && <p className="t-body text-muted">No skills on record yet.</p>}
          <ul className="flex flex-col divide-y divide-line">
            {skills.data?.map((s) => (
              <li key={s.skill_key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2">
                <span className="t-body">{s.name}</span>
                <span className="flex flex-col items-end gap-0.5">
                  <LevelMeter value={s.current_level} label={s.current_level ? `Current level ${s.current_level} of 5` : "No current level"} />
                  {s.self_level !== null && <span className="t-small tabular text-muted">Own rating {s.self_level} of 5</span>}
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="m-enrol" className="flex flex-col gap-2">
          <h3 id="m-enrol" className="t-heading">Courses</h3>
          {enrolments.isError && <ErrorState error={enrolments.error} />}
          {enrolments.isPending && <Skeleton className="h-16 w-full" />}
          {enrolments.data?.length === 0 && <p className="t-body text-muted">No enrolments yet.</p>}
          <ul className="flex flex-col divide-y divide-line">
            {enrolments.data?.map((e) => <EnrolmentRow key={e.id} e={e} />)}
          </ul>
          <div className="flex items-end gap-2 pt-2">
            <SelectField
              label={`Enrol ${member.name.split(" ")[0]} in a course`}
              className="min-w-0 flex-1"
              value={course}
              onChange={(e) => setCourse(e.target.value)}
              placeholder="Choose a course"
              options={(courses.data ?? []).map((c) => ({ value: c.key, label: `${c.title} (${c.hours} h)` }))}
            />
            <Button
              variant="secondary"
              loading={enrol.isPending}
              disabled={!course}
              onClick={() => enrol.mutate({ course_key: course }, { onSuccess: () => setCourse("") })}
            >
              Enrol
            </Button>
          </div>
        </section>
      </div>
      <AssessDialog open={assessing} onOpenChange={setAssessing} source="manager" employeeId={member.employee_id} personName={member.name} />
    </Dialog>
  );
}

function TeamGaps({ gaps, people }: { gaps: TeamGap[]; people: number }) {
  if (gaps.length === 0) {
    return (
      <EmptyState title="No shared skill gaps">
        Gaps appear when your people have a career target and are below its skill levels.
      </EmptyState>
    );
  }
  return (
    <ul className="enter flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
      {gaps.map((g) => (
        <li key={g.skill_key} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3">
          <span className="font-[550]">{g.skill_name}</span>
          <span className="t-body text-muted tabular">
            {g.people} of {people} {people === 1 ? "person" : "people"} below the target, {g.total_gap} levels short in total
          </span>
        </li>
      ))}
    </ul>
  );
}

/** /learning/team: the people you manage, their learning facts and the skills the team lacks. */
export function TeamLearningPage() {
  const [open, setOpen] = useState<TeamMember | null>(null);
  const team = useQuery({ queryKey: [...KEY, "team"], queryFn: learningApi.team });
  const columns: Column<TeamMember>[] = [
    {
      key: "name",
      header: "Person",
      cell: (m) => (
        <button className="text-left hover:underline focus-visible:underline" onClick={() => setOpen(m)} aria-label={`Open ${m.name}`}>
          <span className="block font-[550]">{m.name}</span>
          <span className="block t-small text-muted">{m.job_title}</span>
        </button>
      ),
    },
    { key: "skills", header: "Skills", hideOnMobile: true, cell: (m) => <span className="tabular">{m.skills_count}</span> },
    { key: "open", header: "Open courses", cell: (m) => <span className="tabular">{m.open_enrolments}</span> },
    { key: "passed", header: "Passed", hideOnMobile: true, cell: (m) => <span className="tabular">{m.passed_courses}</span> },
    {
      key: "certs",
      header: "Certifications",
      hideOnMobile: true,
      cell: (m) => (m.expiring_certifications > 0 ? <StatusPill tone="warning">{m.expiring_certifications} to renew</StatusPill> : <span className="text-muted">None to renew</span>),
    },
    {
      key: "target",
      header: "Career target",
      hideOnMobile: true,
      cell: (m) =>
        m.target_step === null ? (
          <span className="text-muted">No target set</span>
        ) : (
          <div>
            <p>{m.target_step}</p>
            <p className="t-small text-muted tabular">{m.gap_count === 0 ? "No gaps" : `${m.gap_count} gaps: ${m.gap_skills.join(", ")}`}</p>
          </div>
        ),
    },
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Team learning" description="Enrol, assess and complete learning for the people you manage." />
      {team.isError && <ErrorState error={team.error} onRetry={() => void team.refetch()} />}
      {team.isPending && <Skeleton className="h-48 w-full" />}
      {team.data && team.data.members.length === 0 && (
        <EmptyState title="No one reports to you">This page lists the people in your reporting line. HR sees the people they manage directly.</EmptyState>
      )}
      {team.data && team.data.members.length > 0 && (
        <>
          <section className="enter flex flex-col gap-3" aria-labelledby="team-gaps">
            <div>
              <h2 id="team-gaps" className="t-heading">Skills the team lacks</h2>
              <p className="t-small text-muted measure">Each person is compared with their own career target. People without a target are not counted.</p>
            </div>
            <TeamGaps gaps={team.data.gaps} people={team.data.members.length} />
          </section>
          <section className="enter flex flex-col gap-3" aria-labelledby="team-people">
            <h2 id="team-people" className="t-heading">People</h2>
            <DataTable caption="Team learning" columns={columns} rows={team.data.members} rowKey={(m) => m.employee_id} />
          </section>
        </>
      )}
      {open && <MemberSheet member={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
