import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Plus, Trash2 } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api, ApiError, type Analysis, type EmployeeSummary, type Recommendation, type RoleInput } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Segmented, SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { ScoreBreakdown } from "@/features/growth/ScoreBreakdown";
import { formatDateTime } from "@/features/requests/labels";

const REC_STATUS: Record<string, { label: string; tone: Tone }> = {
  proposed: { label: "Needs review", tone: "warning" },
  accepted: { label: "Accepted", tone: "success" },
  dismissed: { label: "Dismissed", tone: "neutral" },
};

function MatchRow({ a, onPropose, busy }: { a: Analysis; onPropose: () => void; busy: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex items-center gap-3">
        <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="flex min-w-0 flex-1 items-center gap-3 text-left">
          {open ? <ChevronDown aria-hidden className="size-4 shrink-0 text-muted" /> : <ChevronRight aria-hidden className="size-4 shrink-0 text-muted" />}
          <span className="w-14 shrink-0 t-heading tabular">{a.score.toFixed(1)}</span>
          <span className="min-w-0">
            <span className="block truncate t-body font-[560]">{a.employee_name}</span>
            <span className="block truncate t-small text-muted">{a.job_title}</span>
          </span>
        </button>
        <Button size="sm" variant="secondary" loading={busy} onClick={onPropose}>Propose</Button>
      </div>
      {open && <div className="mt-3 pl-7"><ScoreBreakdown a={a} /></div>}
    </li>
  );
}

function RoleMatch() {
  const qc = useQueryClient();
  const toast = useToast();
  const roles = useQuery({ queryKey: ["role-profiles"], queryFn: api.roleProfiles });
  const [role, setRole] = useState("");
  const matches = useQuery({ queryKey: ["matches", role], queryFn: () => api.matches(role, { limit: 10 }), enabled: !!role });
  const propose = useMutation({
    mutationFn: (employeeId: number) => api.propose(employeeId, role, "role_match"),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["recommendations"] });
      toast({ tone: "success", title: "Recommendation proposed", body: `${r.analysis.employee_name} for ${r.analysis.role_title}. It needs a review before it counts.` });
    },
    onError: (e) => toast({ tone: "error", title: "Not proposed", body: e instanceof ApiError ? e.message : undefined }),
  });
  return (
    <div className="flex flex-col gap-5">
      <SelectField label="Role profile" className="max-w-sm" value={role} onChange={(e) => setRole(e.target.value)} placeholder="Choose a role"
        options={(roles.data ?? []).map((r) => ({ value: r.key, label: r.title }))} />
      {!role && <EmptyState title="Rank people for a role">The ranking covers the people you are allowed to see: your reporting line, or everyone for HR. It is a suggestion; nothing changes until someone reviews it.</EmptyState>}
      {role && matches.isPending && <Skeleton className="h-48 w-full" />}
      {matches.isError && <ErrorState error={matches.error} />}
      {matches.data && (
        <Panel title="Best matches" description="Score from skill levels only. Open a row to see the points behind it.">
          {matches.data.length === 0 ? <p className="t-small text-muted">Nobody in your scope.</p> : (
            <ol className="divide-y divide-line">
              {matches.data.map((a) => <MatchRow key={a.employee_id} a={a} busy={propose.isPending && propose.variables === a.employee_id} onPropose={() => propose.mutate(a.employee_id)} />)}
            </ol>
          )}
        </Panel>
      )}
    </div>
  );
}

function ReviewDialog({ rec, onClose }: { rec: Recommendation; onClose: () => void }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const review = useMutation({
    mutationFn: (d: "accept" | "dismiss") => api.review(rec.id, d, note),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recommendations"] });
      onClose();
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Not saved."),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side title={`${rec.analysis.employee_name} for ${rec.analysis.role_title}`}
      description="Accepting records your decision. It does not change anyone's role, pay or training by itself."
      footer={<>
        <Button variant="secondary" loading={review.isPending && review.variables === "dismiss"} onClick={() => (note.trim() ? review.mutate("dismiss") : setError("Say why you are dismissing it."))}>Dismiss</Button>
        <Button loading={review.isPending && review.variables === "accept"} onClick={() => review.mutate("accept")}>Accept</Button>
      </>}>
      <div className="flex flex-col gap-5">
        <ScoreBreakdown a={rec.analysis} />
        <TextAreaField label="Note" hint="Required when you dismiss. Kept with the recommendation for audit." rows={3} value={note} onChange={(e) => { setNote(e.target.value); setError(null); }} />
        {error && <p role="alert" className="t-small text-danger">{error}</p>}
      </div>
    </Dialog>
  );
}

function Recommendations() {
  const { user } = useAuth();
  const [status, setStatus] = useState("proposed");
  const [reviewing, setReviewing] = useState<Recommendation | null>(null);
  const q = useQuery({ queryKey: ["recommendations", status], queryFn: () => api.recommendations(status || undefined) });
  return (
    <div className="flex flex-col gap-4">
      <SelectField label="Show" className="max-w-60" value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All"
        options={Object.entries(REC_STATUS).map(([value, s]) => ({ value, label: s.label }))} />
      {q.isPending && <Skeleton className="h-32 w-full" />}
      {q.isError && <ErrorState error={q.error} />}
      {q.data?.length === 0 && <EmptyState title="Nothing here">Proposed recommendations wait here until a manager or HR reviews them.</EmptyState>}
      <ul className="flex flex-col gap-3">
        {q.data?.map((r) => (
          <li key={r.id} className="flex flex-col gap-2 rounded-md border border-line bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <p className="t-body font-[560]">{r.analysis.employee_name} for {r.analysis.role_title}</p>
                <StatusPill tone={REC_STATUS[r.status]?.tone ?? "neutral"}>{REC_STATUS[r.status]?.label ?? r.status}</StatusPill>
              </div>
              <p className="t-small text-muted">
                Score {r.analysis.score.toFixed(1)}, proposed by {r.created_by} on {formatDateTime(r.created_at)}
                {r.reviewed_by && `. ${r.status === "accepted" ? "Accepted" : "Dismissed"} by ${r.reviewed_by}${r.review_note ? `: “${r.review_note}”` : ""}`}
              </p>
            </div>
            {r.status === "proposed" && (r.created_by === user?.display_name
              // The server refuses a review by the proposer (four-eyes), so do not offer one.
              ? <p className="enter t-small text-muted">Another reviewer must decide</p>
              : <Button size="sm" onClick={() => setReviewing(r)}>Review</Button>)}
          </li>
        ))}
      </ul>
      {reviewing && <ReviewDialog rec={reviewing} onClose={() => setReviewing(null)} />}
    </div>
  );
}

function RoleProfiles() {
  const qc = useQueryClient();
  const toast = useToast();
  const roles = useQuery({ queryKey: ["role-profiles"], queryFn: api.roleProfiles });
  const skills = useQuery({ queryKey: ["skills"], queryFn: api.skills });
  const [edit, setEdit] = useState<RoleInput | null>(null);
  const save = useMutation({
    mutationFn: (r: RoleInput) => api.saveRoleProfile(r),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["role-profiles"] });
      toast({ tone: "success", title: "Role profile saved" });
      setEdit(null);
    },
  });
  const names = Object.fromEntries((skills.data ?? []).map((s) => [s.key, s.name]));
  return (
    <div className="flex flex-col gap-4">
      <Button className="w-fit" onClick={() => setEdit({ key: "", title: "", description: "", skills: [{ skill_key: skills.data?.[0]?.key ?? "", level: 3, weight: 3 }] })}>
        <Plus aria-hidden className="size-4" /> New role profile
      </Button>
      {roles.isPending && <Skeleton className="h-32 w-full" />}
      {roles.isError && <ErrorState error={roles.error} onRetry={() => roles.refetch()} />}
      {roles.data?.length === 0 && <EmptyState title="No role profiles yet">A role profile lists the skills and levels a job needs. Create one to rank people against it.</EmptyState>}
      <ul className="grid gap-3 md:grid-cols-2">
        {roles.data?.map((r) => (
          <li key={r.key} className="rounded-md border border-line bg-surface p-4">
            <div className="flex items-start justify-between gap-3">
              <p className="t-body font-[600]">{r.title}</p>
              <Button size="sm" variant="ghost" onClick={() => setEdit({ key: r.key, title: r.title, description: r.description, skills: r.skills })}>Edit</Button>
            </div>
            <p className="t-small text-muted">{r.description}</p>
            <p className="pt-2 t-small">{r.skills.map((s) => `${names[s.skill_key] ?? s.skill_key} ${s.level}`).join(", ")}</p>
          </li>
        ))}
      </ul>
      {edit && (
        <Dialog open onOpenChange={(o) => !o && setEdit(null)} side title={edit.key ? `Edit ${edit.title}` : "New role profile"}
          description="Job requirements only: skills, required level (1 to 5) and weight (1 to 5)."
          footer={<><Button variant="secondary" onClick={() => setEdit(null)}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate(edit)}>Save</Button></>}>
          <div className="flex flex-col gap-4">
            <TextField label="Title" value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value, key: edit.key || e.target.value.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") })} />
            <TextField label="Description" value={edit.description ?? ""} onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
            {edit.skills.map((s, i) => (
              <div key={i} className="grid grid-cols-[1fr_72px_72px_auto] items-end gap-2">
                <SelectField label="Skill" value={s.skill_key} options={(skills.data ?? []).map((k) => ({ value: k.key, label: k.name }))}
                  onChange={(e) => setEdit({ ...edit, skills: edit.skills.map((x, j) => (j === i ? { ...x, skill_key: e.target.value } : x)) })} />
                <SelectField label="Level" value={String(s.level)} options={[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))}
                  onChange={(e) => setEdit({ ...edit, skills: edit.skills.map((x, j) => (j === i ? { ...x, level: Number(e.target.value) } : x)) })} />
                <SelectField label="Weight" value={String(s.weight)} options={[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))}
                  onChange={(e) => setEdit({ ...edit, skills: edit.skills.map((x, j) => (j === i ? { ...x, weight: Number(e.target.value) } : x)) })} />
                <Button variant="ghost" size="sm" className="mb-1" aria-label="Remove skill" disabled={edit.skills.length === 1}
                  onClick={() => setEdit({ ...edit, skills: edit.skills.filter((_, j) => j !== i) })}><Trash2 aria-hidden className="size-4" /></Button>
              </div>
            ))}
            <Button variant="secondary" size="sm" className="w-fit" disabled={edit.skills.length >= 12}
              onClick={() => setEdit({ ...edit, skills: [...edit.skills, { skill_key: skills.data?.[0]?.key ?? "", level: 3, weight: 3 }] })}>
              <Plus aria-hidden className="size-4" /> Add skill
            </Button>
            {save.isError && <p role="alert" className="t-small text-danger">{save.error instanceof ApiError ? save.error.message : "Not saved."}</p>}
          </div>
        </Dialog>
      )}
    </div>
  );
}

/** One person against one role: the same score and breakdown as the ranking, without ranking everyone. */
function EmployeeAnalysis() {
  const roles = useQuery({ queryKey: ["role-profiles"], queryFn: api.roleProfiles });
  const [role, setRole] = useState("");
  const [search, setSearch] = useState("");
  const [person, setPerson] = useState<EmployeeSummary | null>(null);
  const people = useQuery({ queryKey: ["employees", "pick", search], queryFn: () => api.employees({ q: search.trim(), limit: 6, offset: 0 }), enabled: !person && search.trim().length >= 2 });
  const choosing = !person && !!people.data; // the matches are shown until one is picked
  const analysis = useQuery({ queryKey: ["employee-analysis", person?.id, role], queryFn: () => api.employeeAnalysis(person!.id, role), enabled: !!person && !!role });
  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-4 sm:max-w-xl sm:grid-cols-2">
        <TextField label="Employee" placeholder="Search by name or job title" value={person ? `${person.first_name} ${person.last_name}` : search}
          onChange={(e) => { setPerson(null); setSearch(e.target.value); }} />
        <SelectField label="Role profile" value={role} onChange={(e) => setRole(e.target.value)} placeholder="Choose a role"
          options={(roles.data ?? []).map((r) => ({ value: r.key, label: r.title }))} />
      </div>
      {people.isError && <ErrorState error={people.error} />}
      {choosing && people.data && (
        <ul className="enter flex max-w-xl flex-col divide-y divide-line rounded-md border border-line bg-surface" aria-label="People found">
          {people.data.items.length === 0 && <li className="px-4 py-3 t-small text-muted">Nobody matches “{search.trim()}”.</li>}
          {people.data.items.map((e) => (
            <li key={e.id}>
              <button className="flex w-full flex-col px-4 py-2 text-left hover:bg-sunken" onClick={() => setPerson(e)}>
                <span className="t-body font-[560]">{e.first_name} {e.last_name}</span>
                <span className="t-small text-muted">{e.job_title}, {e.department_name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {(!person || !role) && !choosing && <EmptyState title="Choose a person and a role">You'll see the score, the points behind it and the training that would close each gap.</EmptyState>}
      {person && role && analysis.isPending && <Skeleton className="h-48 w-full" />}
      {analysis.isError && <ErrorState error={analysis.error} onRetry={() => analysis.refetch()} />}
      {person && role && analysis.data && <div className="enter"><Panel title={`${analysis.data.employee_name}, ${analysis.data.job_title}`}><ScoreBreakdown a={analysis.data} /></Panel></div>}
    </div>
  );
}

export function TalentPage() {
  const { can } = useAuth();
  type View = "match" | "recs" | "analysis" | "roles";
  const [view, setView] = useState<View>("match");
  const options: { value: View; label: string }[] = [
    { value: "match", label: "Role match" },
    { value: "recs", label: "Recommendations" },
    { value: "analysis", label: "Employee analysis" },
    ...(can("talent:configure") ? [{ value: "roles" as const, label: "Role profiles" }] : []),
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Talent decisions"
        description="Explainable suggestions for development and internal moves. People decide: every recommendation needs a review, and accepting one changes nothing automatically."
        actions={<Segmented label="Talent view" value={view} onChange={setView} options={options} />} />
      {view === "match" && <RoleMatch />}
      {view === "recs" && <Recommendations />}
      {view === "analysis" && <EmployeeAnalysis />}
      {view === "roles" && <RoleProfiles />}
    </div>
  );
}
