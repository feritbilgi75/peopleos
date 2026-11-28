import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { ArrowRight } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { SelectField, Segmented } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { learningApi, type Course, type Enrolment, type Program } from "@/services/talent/learning";
import { DELIVERY, EnrolmentStatus, KEY, LEVEL_NAME, errorText, formatDate, useEnrol } from "./shared";

type View = "catalogue" | "programs" | "mine";

function SeatsText({ c }: { c: Course }) {
  if (c.capacity === null) return <span className="text-muted">No seat limit</span>;
  if (c.seats_left === 0) return <StatusPill tone="warning">Full</StatusPill>;
  return <span className="tabular">{c.seats_left} of {c.capacity} seats left</span>;
}

function CourseAction({ course }: { course: Course }) {
  const enrol = useEnrol();
  if (course.my_status === "enrolled") return <StatusPill tone="info">Enrolled</StatusPill>;
  const full = course.seats_left === 0;
  return (
    <span className="inline-flex items-center gap-2">
      {course.my_status === "passed" && <StatusPill tone="success">Passed</StatusPill>}
      <Button
        size="sm"
        variant={course.my_status === "passed" ? "ghost" : "secondary"}
        loading={enrol.isPending}
        disabled={full || !course.active}
        aria-label={`${course.my_status === "passed" ? "Enrol again in" : "Enrol in"} ${course.title}`}
        onClick={() => enrol.mutate({ course_key: course.key })}
      >
        {course.my_status === "passed" ? "Again" : "Enrol"}
      </Button>
    </span>
  );
}

function Catalogue() {
  const [q, setQ] = useState("");
  const [skill, setSkill] = useState("");
  const skills = useQuery({ queryKey: [...KEY, "skills"], queryFn: learningApi.skills, staleTime: 5 * 60_000 });
  const courses = useQuery({
    queryKey: [...KEY, "courses", q.trim(), skill],
    queryFn: () => learningApi.courses({ q: q.trim() || undefined, skill_key: skill || undefined }),
    placeholderData: keepPreviousData,
  });
  const columns: Column<Course>[] = [
    {
      key: "title",
      header: "Course",
      cell: (c) => (
        <div className="min-w-0">
          <p className="font-[550]">{c.title}</p>
          <p className="t-small text-muted">
            {[c.provider, c.delivery ? DELIVERY[c.delivery] ?? c.delivery : null].filter(Boolean).join(" · ") || c.skill_name}
          </p>
        </div>
      ),
    },
    { key: "skill", header: "Skill", hideOnMobile: true, cell: (c) => c.skill_name },
    {
      key: "level",
      header: "Reaches",
      cell: (c) => (
        <span className="tabular">
          Level {c.target_level}
          <span className="hidden text-muted lg:inline"> ({LEVEL_NAME[c.target_level]})</span>
        </span>
      ),
    },
    { key: "hours", header: "Hours", hideOnMobile: true, cell: (c) => <span className="tabular">{c.hours} h</span> },
    { key: "seats", header: "Seats", hideOnMobile: true, cell: (c) => <SeatsText c={c} /> },
    { key: "action", header: "", className: "text-right", cell: (c) => <CourseAction course={c} /> },
  ];
  return (
    <div className="enter flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_16rem]">
        <TextField label="Search courses" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Course title" autoComplete="off" />
        <SelectField
          label="Skill"
          value={skill}
          onChange={(e) => setSkill(e.target.value)}
          placeholder="All skills"
          options={(skills.data ?? []).map((s) => ({ value: s.key, label: s.name }))}
        />
      </div>
      {courses.isError ? (
        <ErrorState error={courses.error} onRetry={() => void courses.refetch()} />
      ) : (
        <DataTable
          caption="Course catalogue"
          columns={columns}
          rows={courses.data}
          rowKey={(c) => c.key}
          loading={courses.isPending}
          emptyText="No course matches. Try another skill or a shorter search."
        />
      )}
    </div>
  );
}

function ProgramCard({ program }: { program: Program }) {
  const enrol = useEnrol();
  return (
    <li className="enter rounded-md border border-line bg-surface p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="t-heading">{program.title}</h3>
          {program.description && <p className="t-body text-muted measure">{program.description}</p>}
        </div>
        <Button variant="secondary" loading={enrol.isPending} onClick={() => enrol.mutate({ program_key: program.key })} aria-label={`Enrol in program ${program.title}`}>
          Enrol in the program
        </Button>
      </div>
      <ol className="mt-4 flex flex-col divide-y divide-line">
        {program.courses.map((c, i) => (
          <li key={c.key} className="flex items-baseline justify-between gap-4 py-2 t-body">
            <span><span className="tabular text-subtle">{i + 1}. </span>{c.title}</span>
            <span className="tabular t-small text-muted">{c.hours} h</span>
          </li>
        ))}
      </ol>
      <p className="mt-3 t-small text-muted tabular">{program.courses.length} courses, {program.total_hours} hours in total. Courses you already follow are skipped.</p>
    </li>
  );
}

function Programs() {
  const programs = useQuery({ queryKey: [...KEY, "programs"], queryFn: learningApi.programs });
  if (programs.isError) return <ErrorState error={programs.error} onRetry={() => void programs.refetch()} />;
  if (programs.isPending) return <Skeleton className="h-40 w-full" />;
  if (programs.data.length === 0) {
    return <EmptyState title="No training programs yet">HR groups courses into programs. They show up here when they exist.</EmptyState>;
  }
  return <ul className="flex flex-col gap-4">{programs.data.map((p) => <ProgramCard key={p.key} program={p} />)}</ul>;
}

function MyEnrolments({ onBrowse }: { onBrowse: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [leaving, setLeaving] = useState<Enrolment | null>(null);
  const rows = useQuery({ queryKey: [...KEY, "enrolments", "me"], queryFn: () => learningApi.enrolments() });
  const withdraw = useMutation({
    mutationFn: (id: number) => learningApi.withdraw(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "You left the course" });
      setLeaving(null);
    },
    onError: (e) => toast({ tone: "error", title: "Could not withdraw", body: errorText(e) }),
  });
  const columns: Column<Enrolment>[] = [
    {
      key: "course",
      header: "Course",
      cell: (e) => (
        <div>
          <p className="font-[550]">{e.course_title}</p>
          <p className="t-small text-muted">{e.skill_name}{e.program_key ? ` · part of a program` : ""}</p>
        </div>
      ),
    },
    { key: "status", header: "Status", cell: (e) => <EnrolmentStatus enrolment={e} /> },
    { key: "enrolled", header: "Enrolled", hideOnMobile: true, cell: (e) => <span className="tabular">{formatDate(e.enrolled_at)}</span> },
    { key: "done", header: "Finished", hideOnMobile: true, cell: (e) => <span className="tabular">{formatDate(e.completed_at) || "–"}</span> },
    {
      key: "action",
      header: "",
      className: "text-right",
      cell: (e) =>
        e.status === "enrolled" ? (
          <Button size="sm" variant="ghost" aria-label={`Leave ${e.course_title}`} onClick={() => setLeaving(e)}>Leave course</Button>
        ) : null,
    },
  ];
  if (rows.isError) return <ErrorState error={rows.error} onRetry={() => void rows.refetch()} />;
  if (rows.data?.length === 0) {
    return (
      <EmptyState
        title="You are not enrolled in anything yet"
        action={<Button variant="secondary" onClick={onBrowse}>Browse the catalogue</Button>}
      >
        Pick a course from the catalogue. Your manager can also enrol you, and you will see it here.
      </EmptyState>
    );
  }
  return (
    <div className="enter flex flex-col gap-3">
      <DataTable caption="My enrolments" columns={columns} rows={rows.data} rowKey={(e) => e.id} loading={rows.isPending} />
      <p className="t-small text-muted measure">A manager or HR marks a course as passed. A passed course can raise your skill level.</p>
      <ConfirmDialog
        open={leaving !== null}
        onOpenChange={(o) => !o && setLeaving(null)}
        title="Leave this course?"
        body={leaving ? `You will no longer be enrolled in ${leaving.course_title}. You can enrol again later.` : ""}
        confirmLabel="Leave course"
        destructive
        busy={withdraw.isPending}
        onConfirm={() => leaving && withdraw.mutate(leaving.id)}
      />
    </div>
  );
}

/** /learning: the course catalogue, training programs and your own enrolments. */
export function LearningPage() {
  const { can } = useAuth();
  const [view, setView] = useState<View>("catalogue");
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Learning"
        description="Find a course, join a training program and follow your enrolments."
        actions={
          <Link to="/learning/me" className="inline-flex h-9 items-center gap-2 rounded-md border border-line-strong bg-surface px-4 t-body font-[550] hover:bg-sunken">
            My skills and suggestions
            <ArrowRight aria-hidden className="size-4" />
          </Link>
        }
      />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented
          label="Learning views"
          value={view}
          onChange={setView}
          options={[
            { value: "catalogue", label: "Catalogue" },
            { value: "programs", label: "Programs" },
            { value: "mine", label: "My enrolments" },
          ]}
        />
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {can("learning:team") && (
            <Link to="/learning/team" className="t-small font-[550] text-accent hover:underline">Team learning</Link>
          )}
          {can("learning:manage") && (
            <Link to="/admin/courses" className="t-small font-[550] text-accent hover:underline">Manage courses</Link>
          )}
        </div>
      </div>
      {view === "catalogue" && <Catalogue />}
      {view === "programs" && <Programs />}
      {view === "mine" && <MyEnrolments onBrowse={() => setView("catalogue")} />}
    </div>
  );
}
