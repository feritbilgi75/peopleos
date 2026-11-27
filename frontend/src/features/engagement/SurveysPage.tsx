import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowLeft, EyeOff, Plus, Trash2 } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api, ApiError, type ResultGroup, type Survey, type SurveyInput } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Segmented, SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";

const STATUS: Record<string, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "neutral" },
  open: { label: "Open", tone: "success" },
  closed: { label: "Closed", tone: "neutral" },
};
const SENTIMENT_TONE: Record<string, Tone> = { positive: "success", neutral: "neutral", negative: "danger" };

function SurveyCard({ s }: { s: Survey }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const status = useMutation({
    mutationFn: (next: "open" | "closed") => api.setSurveyStatus(s.id, next),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["surveys"] });
      toast({ tone: "success", title: r.status === "open" ? "Survey opened" : "Survey closed", body: r.status === "open" ? "Everyone in the audience has been notified." : undefined });
    },
  });
  const manage = can("engagement:manage");
  return (
    <li className="flex flex-col gap-3 rounded-md border border-line bg-surface p-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <p className="t-body font-[600]">{s.title}</p>
          <StatusPill tone={STATUS[s.status]?.tone ?? "neutral"}>{STATUS[s.status]?.label ?? s.status}</StatusPill>
          {s.anonymous && <StatusPill tone="info">Anonymous</StatusPill>}
        </div>
        <p className="t-small text-muted measure">{s.description}</p>
        <p className="pt-1 t-small text-subtle">
          {s.questions.length} question{s.questions.length === 1 ? "" : "s"} for {s.audience.toLowerCase() === "everyone" ? "everyone" : s.audience}
          {manage && s.responses !== null && `, ${s.responses} response${s.responses === 1 ? "" : "s"}`}
        </p>
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        {s.status === "open" && !s.responded && <Link to={`/surveys/${s.id}`}><Button size="sm">Answer</Button></Link>}
        {s.responded && <StatusPill tone="success">You answered</StatusPill>}
        {can("engagement:report") && s.status !== "draft" && <Link to={`/surveys/${s.id}/results`}><Button size="sm" variant="secondary">Results</Button></Link>}
        {manage && s.status === "draft" && <Button size="sm" variant="secondary" loading={status.isPending} onClick={() => status.mutate("open")}>Open survey</Button>}
        {manage && s.status === "open" && <Button size="sm" variant="ghost" loading={status.isPending} onClick={() => status.mutate("closed")}>Close</Button>}
      </div>
    </li>
  );
}

function NewSurveyDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const depts = useQuery({ queryKey: ["departments"], queryFn: api.departments });
  const [form, setForm] = useState<SurveyInput>({ title: "", description: "", anonymous: true, audience_department_id: null, questions: [{ kind: "scale", prompt: "" }] });
  const save = useMutation({
    mutationFn: () => api.createSurvey({ ...form, questions: form.questions.filter((q) => q.prompt.trim()) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["surveys"] });
      onOpenChange(false);
    },
  });
  const setQ = (i: number, patch: Partial<SurveyInput["questions"][number]>) =>
    setForm((f) => ({ ...f, questions: f.questions.map((q, j) => (j === i ? { ...q, ...patch } : q)) }));
  return (
    <Dialog open={open} onOpenChange={onOpenChange} side title="New survey" description="Saved as a draft. Nobody sees it until you open it."
      footer={<><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate()}>Save draft</Button></>}>
      <div className="flex flex-col gap-4">
        <TextField label="Title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
        <TextAreaField label="Introduction" rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
        <SelectField label="Who is asked" value={form.audience_department_id?.toString() ?? ""} placeholder="Everyone"
          options={(depts.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))}
          onChange={(e) => setForm({ ...form, audience_department_id: e.target.value ? Number(e.target.value) : null })} />
        <label className="flex items-start gap-2 t-body">
          <input type="checkbox" className="mt-1 size-4 accent-[var(--color-accent)]" checked={form.anonymous} onChange={(e) => setForm({ ...form, anonymous: e.target.checked })} />
          <span>Anonymous<span className="block t-small text-muted">Answers are stored without any link to the person. Results show only for groups of 5 or more.</span></span>
        </label>
        <fieldset className="flex flex-col gap-3">
          <legend className="t-small font-[550]">Questions</legend>
          {form.questions.map((q, i) => (
            <div key={i} className="grid grid-cols-[1fr_auto] items-end gap-2 sm:grid-cols-[130px_1fr_auto]">
              <SelectField label="Type" className="col-span-2 sm:col-span-1" value={q.kind} onChange={(e) => setQ(i, { kind: e.target.value as "scale" | "text" })}
                options={[{ value: "scale", label: "Scale 1 to 5" }, { value: "text", label: "Written answer" }]} />
              <TextField label={`Question ${i + 1}`} value={q.prompt} onChange={(e) => setQ(i, { prompt: e.target.value })} />
              <Button variant="ghost" size="sm" className="mb-1" aria-label={`Remove question ${i + 1}`} disabled={form.questions.length === 1}
                onClick={() => setForm((f) => ({ ...f, questions: f.questions.filter((_, j) => j !== i) }))}>
                <Trash2 aria-hidden className="size-4" />
              </Button>
            </div>
          ))}
          <Button variant="secondary" size="sm" className="w-fit" disabled={form.questions.length >= 15}
            onClick={() => setForm((f) => ({ ...f, questions: [...f.questions, { kind: "scale", prompt: "" }] }))}>
            <Plus aria-hidden className="size-4" /> Add question
          </Button>
        </fieldset>
        {save.isError && <p role="alert" className="t-small text-danger">{save.error instanceof ApiError ? save.error.message : "Not saved."}</p>}
      </div>
    </Dialog>
  );
}

function FeedbackInbox() {
  const q = useQuery({ queryKey: ["feedback"], queryFn: () => api.feedback() });
  if (q.isPending) return <Skeleton className="h-40 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (q.data.length === 0) return <EmptyState title="No written feedback to show">Written answers appear once a survey has at least 5 responses, so nobody can be recognised from what they wrote.</EmptyState>;
  return (
    <div className="flex flex-col gap-3">
      <p className="t-small text-muted measure">Shown without names, departments or dates, in random order. Sentiment is an automated word-list estimate, not a judgement.</p>
      <ul className="flex flex-col gap-2">
        {q.data.map((f, i) => (
          <li key={i} className="rounded-md border border-line bg-surface px-4 py-3">
            <p className="t-body">“{f.text}”</p>
            <p className="mt-1 flex flex-wrap items-center gap-2 t-small text-muted">
              {f.survey_title}, {f.question.toLowerCase()} <StatusPill tone={SENTIMENT_TONE[f.sentiment] ?? "neutral"}>{f.sentiment}</StatusPill>
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function SurveysPage() {
  const { can } = useAuth();
  const [creating, setCreating] = useState(false);
  const [view, setView] = useState<"surveys" | "feedback">("surveys");
  const q = useQuery({ queryKey: ["surveys"], queryFn: api.surveys });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Surveys" description="Short pulse surveys from the People team. Anonymous surveys store your answers without your name."
        actions={can("engagement:manage") ? (
          <div className="flex flex-wrap gap-2">
            <Segmented label="Surveys view" value={view} onChange={setView} options={[{ value: "surveys", label: "Surveys" }, { value: "feedback", label: "Feedback inbox" }]} />
            <Button onClick={() => setCreating(true)}><Plus aria-hidden className="size-4" /> New survey</Button>
          </div>
        ) : undefined} />
      {view === "feedback" ? <FeedbackInbox /> : (
        <>
          {q.isPending && <Skeleton className="h-40 w-full" />}
          {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
          {q.data?.length === 0 && <EmptyState title="No surveys right now">You'll get a notification when the People team opens one for you.</EmptyState>}
          <ul className="flex flex-col gap-3">{q.data?.map((s) => <SurveyCard key={s.id} s={s} />)}</ul>
        </>
      )}
      {creating && <NewSurveyDialog open={creating} onOpenChange={setCreating} />}
    </div>
  );
}

export function SurveyRespondPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["survey", id], queryFn: () => api.survey(id) });
  const [answers, setAnswers] = useState<Record<string, number | string>>({});
  const send = useMutation({
    mutationFn: () => api.respond(id, answers),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["surveys"] });
      qc.invalidateQueries({ queryKey: ["summary"] });
      toast({ tone: "success", title: "Thank you", body: "Your answers were saved." });
      navigate("/surveys");
    },
  });
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} />;
  const s = q.data;
  if (s.responded) return <EmptyState title="You have already answered this survey" action={<Link to="/surveys" className="t-small text-accent hover:underline">Back to surveys</Link>} />;
  return (
    <div className="flex flex-col gap-6">
      <Link to="/surveys" className="inline-flex w-fit items-center gap-1.5 t-small text-muted hover:text-ink"><ArrowLeft aria-hidden className="size-3.5" /> Surveys</Link>
      <PageHeader title={s.title} description={s.description} />
      {s.anonymous && (
        <p className="flex max-w-[68ch] gap-2 rounded-md border border-line bg-surface px-4 py-3 t-small">
          <EyeOff aria-hidden className="mt-0.5 size-4 shrink-0 text-muted" />
          PeopleOS records that you took part, so you can't answer twice. Your answers are stored separately with no link back to you, and results are only shown for groups of 5 or more people.
        </p>
      )}
      <form className="flex max-w-[68ch] flex-col gap-6" onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
        {s.questions.map((qq) => (
          <fieldset key={qq.id} className="flex flex-col gap-2">
            <legend className="t-body font-[560]">{qq.ordinal}. {qq.prompt}</legend>
            {qq.kind === "scale" ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="t-small text-muted">Not at all</span>
                {[1, 2, 3, 4, 5].map((n) => (
                  <label key={n} className="cursor-pointer">
                    <input type="radio" name={`q${qq.id}`} value={n} className="peer sr-only" checked={answers[qq.id] === n} onChange={() => setAnswers((a) => ({ ...a, [qq.id]: n }))} />
                    <span className="grid size-10 place-items-center rounded-md border border-line-strong bg-surface t-body tabular peer-checked:border-accent peer-checked:bg-accent peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-accent">{n}</span>
                  </label>
                ))}
                <span className="t-small text-muted">Completely</span>
              </div>
            ) : (
              <TextAreaField label="Your answer (optional)" rows={3} maxLength={1000} value={String(answers[qq.id] ?? "")} onChange={(e) => setAnswers((a) => ({ ...a, [qq.id]: e.target.value }))} />
            )}
          </fieldset>
        ))}
        {send.isError && <p role="alert" className="t-small text-danger">{send.error instanceof ApiError ? send.error.message : "Not saved."}</p>}
        <Button type="submit" className="w-fit" loading={send.isPending}>Send answers</Button>
      </form>
    </div>
  );
}

function Distribution({ dist, total }: { dist: Record<string, number>; total: number }) {
  return (
    <div className="flex h-2 w-full overflow-hidden rounded-full bg-sunken" role="img" aria-label={`Answers 1 to 5: ${[1, 2, 3, 4, 5].map((n) => dist[n] ?? 0).join(", ")}`}>
      {[1, 2, 3, 4, 5].map((n) => (
        <span key={n} style={{ width: `${((dist[n] ?? 0) / Math.max(total, 1)) * 100}%`, opacity: 0.25 + n * 0.15 }} className="h-full bg-accent" />
      ))}
    </div>
  );
}

// The label the server gives to departments pooled together so none of them can be picked out.
const OTHER_DEPARTMENTS = "Other departments";

/** `waitsForClose`: a manager's own department is withheld until the survey closes, whatever its size. */
function GroupView({ g, k, waitsForClose }: { g: ResultGroup; k: number; waitsForClose: boolean }) {
  if (g.suppressed)
    return (
      <div className="flex items-center justify-between gap-4 py-3">
        <p className="t-body font-[560]">{g.label}</p>
        <p className="enter t-small text-muted">{waitsForClose ? "Results appear after the survey closes" : `Hidden: fewer than ${k} responses`}</p>
      </div>
    );
  return (
    <div className="flex flex-col gap-3 py-3">
      <p className="t-body font-[560]">{g.label} <span className="t-small font-normal text-muted tabular">{g.responses} responses</span></p>
      {g.label === OTHER_DEPARTMENTS && (
        <p className="enter t-small text-muted measure">Departments with fewer than {k} responses are counted together here so none can be picked out.</p>
      )}
      {g.questions.map((q) => {
        const qq = q as { question_id: number; prompt: string; kind: string; responses: number; average?: number; distribution?: Record<string, number>; sentiment?: Record<string, number> };
        return (
          <div key={qq.question_id} className="grid gap-1.5 sm:grid-cols-[minmax(0,1fr)_300px] sm:items-center sm:gap-6">
            <p className="t-small">{qq.prompt}</p>
            {qq.kind === "scale" ? (
              <div className="flex items-center gap-3">
                <span className="w-10 t-body font-[600] tabular">{qq.average?.toFixed(1)}</span>
                <Distribution dist={qq.distribution ?? {}} total={qq.responses} />
              </div>
            ) : (
              <p className="t-small text-muted tabular">
                {qq.responses} written: {qq.sentiment?.positive ?? 0} positive, {qq.sentiment?.neutral ?? 0} neutral, {qq.sentiment?.negative ?? 0} negative
              </p>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function SurveyResultsPage() {
  const { can } = useAuth();
  const id = Number(useParams().id);
  const q = useQuery({ queryKey: ["survey", id, "results"], queryFn: () => api.surveyResults(id) });
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const r = q.data;
  const waitsForClose = r.survey.status === "open" && !can("engagement:manage");
  return (
    <div className="flex flex-col gap-6">
      <Link to="/surveys" className="inline-flex w-fit items-center gap-1.5 t-small text-muted hover:text-ink"><ArrowLeft aria-hidden className="size-3.5" /> Surveys</Link>
      <PageHeader title={`Results: ${r.survey.title}`}
        description={`Averages on a scale from 1 to 5. Any group with fewer than ${r.min_group_size} responses is hidden, including its count, so individual answers can't be inferred.`} />
      <Panel title="Overall"><GroupView g={r.overall} k={r.min_group_size} waitsForClose={waitsForClose} /></Panel>
      {r.departments.length > 0 && (
        <Panel title="By department">
          <div className="divide-y divide-line">{r.departments.map((g) => <GroupView key={g.label} g={g} k={r.min_group_size} waitsForClose={waitsForClose} />)}</div>
        </Panel>
      )}
    </div>
  );
}
