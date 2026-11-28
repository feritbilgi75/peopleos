import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, Segmented, TextAreaField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { learningApi, type Course, type CourseInput, type Program } from "@/services/talent/learning";
import { DELIVERY, FormMessage, KEY, errorText, levelOptions } from "./shared";

const DELIVERY_OPTIONS = Object.entries(DELIVERY).map(([value, label]) => ({ value, label }));

function CourseDialog({ course, onClose }: { course: Course | "new"; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const existing = course === "new" ? null : course;
  const skills = useQuery({ queryKey: [...KEY, "skills"], queryFn: learningApi.skills, staleTime: 5 * 60_000 });
  const [key, setKey] = useState("");
  const [title, setTitle] = useState(existing?.title ?? "");
  const [skill, setSkill] = useState(existing?.skill_key ?? "");
  const [level, setLevel] = useState(String(existing?.target_level ?? 3));
  const [hours, setHours] = useState(String(existing?.hours ?? 8));
  const [provider, setProvider] = useState(existing?.provider ?? "");
  const [delivery, setDelivery] = useState(existing?.delivery ?? "");
  const [capacity, setCapacity] = useState(existing?.capacity ? String(existing.capacity) : "");
  const [active, setActive] = useState(existing?.active ?? true);
  const save = useMutation({
    mutationFn: () => {
      const body: CourseInput = {
        title: title.trim(),
        skill_key: skill,
        target_level: Number(level),
        hours: Number(hours),
        active,
        provider: provider.trim() || null,
        delivery: (delivery || null) as CourseInput["delivery"],
        capacity: capacity ? Number(capacity) : null,
      };
      return existing ? learningApi.updateCourse(existing.key, body) : learningApi.createCourse({ ...body, key });
    },
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: existing ? "Course updated" : "Course added", body: c.title });
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={existing ? "Edit course" : "Add a course"}
      description={existing ? "The key cannot change. Inactive courses stay out of the catalogue and out of suggestions." : "A new course appears in the catalogue at once."}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="course-form" loading={save.isPending} disabled={!skill || title.trim().length < 2 || (!existing && !key)}>
            {existing ? "Save course" : "Add course"}
          </Button>
        </>
      }
    >
      <form id="course-form" onSubmit={submit} className="flex flex-col gap-4">
        {existing ? (
          <p className="t-small text-muted">Key: <code className="tabular">{existing.key}</code></p>
        ) : (
          <TextField label="Key" value={key} onChange={(e) => setKey(e.target.value.toLowerCase())} pattern="[a-z0-9][a-z0-9_-]{1,39}" hint="Lower case letters, digits and dashes, such as py-201." required />
        )}
        <TextField label="Title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} required />
        <SelectField label="Skill" value={skill} onChange={(e) => setSkill(e.target.value)} placeholder="Choose a skill" options={(skills.data ?? []).map((s) => ({ value: s.key, label: s.name }))} required />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="Level it reaches" value={level} onChange={(e) => setLevel(e.target.value)} options={levelOptions} />
          <TextField label="Hours" type="number" min={1} max={400} value={hours} onChange={(e) => setHours(e.target.value)} required />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Provider (optional)" value={provider} onChange={(e) => setProvider(e.target.value)} maxLength={80} />
          <SelectField label="Delivery (optional)" value={delivery} onChange={(e) => setDelivery(e.target.value)} placeholder="Not set" options={DELIVERY_OPTIONS} />
        </div>
        <TextField label="Seat limit (optional)" type="number" min={1} max={1000} value={capacity} onChange={(e) => setCapacity(e.target.value)} hint="Counts people currently enrolled. Leave empty for no limit." />
        <label className="flex items-center gap-2 t-body">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} className="size-4 accent-[var(--color-accent)]" />
          Open for enrolment
        </label>
        {save.isError && <FormMessage>{errorText(save.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

function ProgramDialog({ program, courses, onClose }: { program: Program | "new"; courses: Course[]; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const existing = program === "new" ? null : program;
  const [key, setKey] = useState("");
  const [title, setTitle] = useState(existing?.title ?? "");
  const [description, setDescription] = useState(existing?.description ?? "");
  const [active, setActive] = useState(existing?.active ?? true);
  const [picked, setPicked] = useState<string[]>(existing?.courses.map((c) => c.key) ?? []);
  const toggle = (k: string) => setPicked((p) => (p.includes(k) ? p.filter((x) => x !== k) : [...p, k]));
  const save = useMutation({
    mutationFn: () => {
      const body = { title: title.trim(), description: description.trim(), active, course_keys: picked };
      return existing ? learningApi.updateProgram(existing.key, body) : learningApi.createProgram({ ...body, key });
    },
    onSuccess: (p) => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: existing ? "Program updated" : "Program added", body: p.title });
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={existing ? "Edit program" : "Add a training program"}
      description="Courses run in the order you pick them."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="program-form" loading={save.isPending} disabled={title.trim().length < 2 || (!existing && !key)}>
            {existing ? "Save program" : "Add program"}
          </Button>
        </>
      }
    >
      <form id="program-form" onSubmit={submit} className="flex flex-col gap-4">
        {existing ? (
          <p className="t-small text-muted">Key: <code className="tabular">{existing.key}</code></p>
        ) : (
          <TextField label="Key" value={key} onChange={(e) => setKey(e.target.value.toLowerCase())} pattern="[a-z0-9][a-z0-9_-]{1,39}" required />
        )}
        <TextField label="Title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} required />
        <TextAreaField label="Description (optional)" rows={2} maxLength={1000} value={description} onChange={(e) => setDescription(e.target.value)} />
        <fieldset className="flex flex-col gap-1">
          <legend className="t-small font-[550]">Courses</legend>
          <ul className="max-h-56 overflow-y-auto rounded-md border border-line-strong">
            {courses.map((c) => {
              const at = picked.indexOf(c.key);
              return (
                <li key={c.key} className="border-b border-line last:border-0">
                  <label className="flex items-center gap-3 px-3 py-2 t-body hover:bg-sunken">
                    <input type="checkbox" checked={at >= 0} onChange={() => toggle(c.key)} className="size-4 accent-[var(--color-accent)]" />
                    <span className="min-w-0 flex-1">{c.title}</span>
                    <span className="tabular t-small text-muted">{at >= 0 ? `Step ${at + 1}` : `${c.hours} h`}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        </fieldset>
        <label className="flex items-center gap-2 t-body">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} className="size-4 accent-[var(--color-accent)]" />
          Open for enrolment
        </label>
        {save.isError && <FormMessage>{errorText(save.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

/** /admin/courses: HR keeps the course catalogue and the training programs. */
export function CoursesAdminPage() {
  const [view, setView] = useState<"courses" | "programs">("courses");
  const [editCourse, setEditCourse] = useState<Course | "new" | null>(null);
  const [editProgram, setEditProgram] = useState<Program | "new" | null>(null);
  const courses = useQuery({ queryKey: [...KEY, "courses", "", ""], queryFn: () => learningApi.courses() });
  const programs = useQuery({ queryKey: [...KEY, "programs"], queryFn: learningApi.programs });
  const courseColumns: Column<Course>[] = [
    {
      key: "title",
      header: "Course",
      cell: (c) => (
        <div>
          <p className="font-[550]">{c.title}</p>
          <p className="t-small text-muted"><code className="tabular">{c.key}</code> · {c.skill_name}</p>
        </div>
      ),
    },
    { key: "level", header: "Reaches", hideOnMobile: true, cell: (c) => <span className="tabular">Level {c.target_level}</span> },
    { key: "hours", header: "Hours", hideOnMobile: true, cell: (c) => <span className="tabular">{c.hours} h</span> },
    {
      key: "seats",
      header: "Enrolled",
      hideOnMobile: true,
      cell: (c) => <span className="tabular">{c.enrolled_count}{c.capacity ? ` of ${c.capacity}` : ""}</span>,
    },
    { key: "status", header: "Status", cell: (c) => (c.active ? <StatusPill tone="success">Open</StatusPill> : <StatusPill tone="neutral">Inactive</StatusPill>) },
    { key: "edit", header: "", className: "text-right", cell: (c) => <Button size="sm" variant="ghost" aria-label={`Edit ${c.title}`} onClick={() => setEditCourse(c)}>Edit</Button> },
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Courses"
        description="Maintain the course catalogue and group courses into training programs."
        actions={
          view === "courses" ? (
            <Button onClick={() => setEditCourse("new")}><Plus aria-hidden className="size-4" />Add a course</Button>
          ) : (
            <Button onClick={() => setEditProgram("new")}><Plus aria-hidden className="size-4" />Add a program</Button>
          )
        }
      />
      <Segmented
        label="Catalogue sections"
        value={view}
        onChange={setView}
        options={[
          { value: "courses", label: "Courses", count: courses.data?.length },
          { value: "programs", label: "Programs", count: programs.data?.length },
        ]}
      />
      {view === "courses" &&
        (courses.isError ? (
          <ErrorState error={courses.error} onRetry={() => void courses.refetch()} />
        ) : (
          <div className="enter">
            <DataTable caption="All courses" columns={courseColumns} rows={courses.data} rowKey={(c) => c.key} loading={courses.isPending} />
          </div>
        ))}
      {view === "programs" &&
        (programs.isError ? (
          <ErrorState error={programs.error} onRetry={() => void programs.refetch()} />
        ) : programs.isPending ? (
          <Skeleton className="h-32 w-full" />
        ) : programs.data.length === 0 ? (
          <EmptyState title="No programs yet" action={<Button variant="secondary" onClick={() => setEditProgram("new")}>Add a program</Button>}>
            A program is an ordered group of courses people can join in one step.
          </EmptyState>
        ) : (
          <ul className="enter flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
            {programs.data.map((p) => (
              <li key={p.key} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div className="min-w-0">
                  <p className="font-[550]">{p.title}</p>
                  <p className="t-small text-muted tabular">{p.courses.length} courses, {p.total_hours} hours</p>
                </div>
                <span className="flex items-center gap-3">
                  {p.active ? <StatusPill tone="success">Open</StatusPill> : <StatusPill tone="neutral">Inactive</StatusPill>}
                  <Button size="sm" variant="ghost" aria-label={`Edit ${p.title}`} onClick={() => setEditProgram(p)}>Edit</Button>
                </span>
              </li>
            ))}
          </ul>
        ))}
      {editCourse && <CourseDialog course={editCourse} onClose={() => setEditCourse(null)} />}
      {editProgram && <ProgramDialog program={editProgram} courses={courses.data ?? []} onClose={() => setEditProgram(null)} />}
    </div>
  );
}
