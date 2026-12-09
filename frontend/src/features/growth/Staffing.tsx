/**
 * Recruitment shortlists and team allocation suggestions (FR-DECISION-007/008).
 * Every result is a suggestion: a second person reviews it, and accepting it changes nothing
 * by itself. Items appear with the shared `.enter` spring (styles/motion.css, from Feel).
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useAuth } from "@/app/auth";
import { ApiError } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime } from "@/features/requests/labels";
import { staffingApi, type AllocationOption, type RankedApplication, type StaffingKind, type StaffingRecommendation } from "./staffingApi";

export const HUMAN_DECIDES = "A suggestion — the decision is a person's. Nothing changes until someone else reviews it.";

const REC_STATUS: Record<string, { label: string; tone: Tone }> = {
  proposed: { label: "Needs review", tone: "warning" },
  accepted: { label: "Accepted", tone: "success" },
  dismissed: { label: "Dismissed", tone: "neutral" },
};

const MODE: Record<string, { label: string; tone: Tone }> = {
  temporary: { label: "Temporary assignment", tone: "info" },
  permanent: { label: "Permanent move", tone: "warning" },
};

function Reasons({ items }: { items: string[] }) {
  return (
    <ul className="flex list-disc flex-col gap-1 pl-5 t-small text-muted">
      {items.map((r) => <li key={r}>{r}</li>)}
    </ul>
  );
}

function ApplicationRow({ a }: { a: RankedApplication }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="enter py-3 first:pt-0 last:pb-0">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="flex w-full min-w-0 items-center gap-3 text-left">
        {open ? <ChevronDown aria-hidden className="size-4 shrink-0 text-muted" /> : <ChevronRight aria-hidden className="size-4 shrink-0 text-muted" />}
        <span className="w-8 shrink-0 t-small text-muted tabular">{a.rank}.</span>
        <span className="w-16 shrink-0 t-heading tabular">{a.score === null ? "—" : a.score.toFixed(1)}</span>
        <span className="min-w-0 flex-1">
          <span className="block truncate t-body font-[560]">{a.label}</span>
          <span className="block truncate t-small text-muted">
            {a.score === null ? "Not screened yet" : a.missing_required.length ? `Missing required: ${a.missing_required.join(", ")}` : `Found: ${a.matched.join(", ") || "none"}`}
          </span>
        </span>
        <StatusPill tone="neutral">{a.stage.charAt(0).toUpperCase() + a.stage.slice(1)}</StatusPill>
      </button>
      {open && <div className="enter mt-3 pl-11"><Reasons items={a.reasons} /></div>}
    </li>
  );
}

export function HiringShortlist() {
  const qc = useQueryClient();
  const toast = useToast();
  const reqs = useQuery({ queryKey: ["decision-requisitions"], queryFn: staffingApi.requisitions });
  const [id, setId] = useState("");
  const list = useQuery({ queryKey: ["decision-shortlist", id], queryFn: () => staffingApi.shortlist(Number(id)), enabled: !!id });
  const propose = useMutation({
    mutationFn: () => staffingApi.proposeRecruitment(Number(id)),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["staffing-recs"] });
      toast({ tone: "success", title: "Shortlist proposed", body: `${r.subject_label}. Someone else reviews it before it counts.` });
    },
    onError: (e) => toast({ tone: "error", title: "Not proposed", body: e instanceof ApiError ? e.message : undefined }),
  });
  return (
    <div className="flex flex-col gap-5">
      <SelectField label="Open requisition" className="max-w-md" value={id} onChange={(e) => setId(e.target.value)} placeholder="Choose a requisition"
        options={(reqs.data ?? []).map((r) => ({ value: String(r.id), label: `${r.title}, ${r.department_name}` }))} />
      {reqs.isError && <ErrorState error={reqs.error} onRetry={() => reqs.refetch()} />}
      {reqs.data?.length === 0 && <EmptyState title="No open requisitions you manage">HR sees every open requisition; a hiring manager sees their own.</EmptyState>}
      {!id && !!reqs.data?.length && <EmptyState title="Rank the applications for a requisition">The order comes from Module 2's CV screening score. Names, e-mail, photo, source and personal attributes are never inputs.</EmptyState>}
      {id && list.isPending && <Skeleton className="h-48 w-full" />}
      {list.isError && <ErrorState error={list.error} />}
      {list.data && (
        <div className="enter">
          <Panel title={`Shortlist for ${list.data.title}`} description={HUMAN_DECIDES}>
            <div className="flex flex-col gap-5">
              <Reasons items={list.data.reasons} />
              {list.data.ranked.length === 0 ? <p className="t-small text-muted">No application is in an open stage.</p> : (
                <ol className="divide-y divide-line" aria-label="Ranked applications">
                  {list.data.ranked.map((a) => <ApplicationRow key={a.application_id} a={a} />)}
                </ol>
              )}
              <Button className="w-fit" variant="secondary" loading={propose.isPending} disabled={list.data.ranked.length === 0} onClick={() => propose.mutate()}>Propose for review</Button>
            </div>
          </Panel>
        </div>
      )}
      <ReviewList kind="recruitment" />
    </div>
  );
}

function AllocationCard({ o, onPropose, busy }: { o: AllocationOption; onPropose: () => void; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const mode = MODE[o.mode];
  return (
    <li className="enter flex flex-col gap-3 rounded-md border border-line bg-surface p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="t-body font-[600]">{o.department_name}: {o.skill_name} at level {o.target_level}</p>
            <StatusPill tone={mode?.tone ?? "neutral"}>{mode?.label ?? o.mode}</StatusPill>
          </div>
          <p className="t-small text-muted">
            {o.people_short} {o.people_short === 1 ? "person" : "people"} short of the target.{" "}
            {o.donors.length ? `Spare in ${o.donors.slice(0, 3).map((d) => `${d.department_name} (${d.spare})`).join(", ")}.` : "No team has spare people at this level."}
          </p>
        </div>
        <Button size="sm" variant="secondary" loading={busy} onClick={onPropose}>Propose</Button>
      </div>
      <button onClick={() => setOpen((v) => !v)} aria-expanded={open} className="flex w-fit items-center gap-1 t-small text-muted hover:text-ink">
        {open ? <ChevronDown aria-hidden className="size-4" /> : <ChevronRight aria-hidden className="size-4" />} Why this suggestion
      </button>
      {open && <div className="enter"><Reasons items={o.reasons} /></div>}
    </li>
  );
}

export function TeamAllocation() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["decision-allocation"], queryFn: staffingApi.allocation });
  const propose = useMutation({
    mutationFn: (o: AllocationOption) => staffingApi.proposeAllocation(o.department_id, o.skill_key),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["staffing-recs"] });
      toast({ tone: "success", title: "Allocation proposed", body: `${r.subject_label}. Someone else reviews it before it counts.` });
    },
    onError: (e) => toast({ tone: "error", title: "Not proposed", body: e instanceof ApiError ? e.message : undefined }),
  });
  const first = q.data?.[0];
  return (
    <div className="flex flex-col gap-5">
      <Panel title="Where a team is short of a skill" description={HUMAN_DECIDES}>
        <div className="flex flex-col gap-4">
          <p className="t-small text-muted">
            Gaps come from Module 3's skill targets; spare people are counted per team, never named, and pay is never shown.
            {first && ` Teams under ${first.min_group_size} people are left out${first.hidden_departments ? ` (${first.hidden_departments} hidden)` : ""}.`}
          </p>
          {q.isPending && <Skeleton className="h-40 w-full" />}
          {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
          {q.data?.length === 0 && <EmptyState title="No visible shortage">Every team that is large enough to show meets its skill targets.</EmptyState>}
          <ul className="flex flex-col gap-3" aria-label="Allocation suggestions">
            {q.data?.map((o) => (
              <AllocationCard key={`${o.department_id}-${o.skill_key}`} o={o}
                busy={propose.isPending && propose.variables === o} onPropose={() => propose.mutate(o)} />
            ))}
          </ul>
        </div>
      </Panel>
      <ReviewList kind="allocation" />
    </div>
  );
}

function ReviewDialog({ rec, onClose }: { rec: StaffingRecommendation; onClose: () => void }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const review = useMutation({
    mutationFn: (d: "accept" | "dismiss") => staffingApi.review(rec.id, d, note),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["staffing-recs"] });
      onClose();
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Not saved."),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side title={rec.subject_label}
      description="Accepting records your decision. No application changes stage and nobody moves team because of it."
      footer={<>
        <Button variant="secondary" loading={review.isPending && review.variables === "dismiss"} onClick={() => (note.trim() ? review.mutate("dismiss") : setError("Say why you are dismissing it."))}>Dismiss</Button>
        <Button loading={review.isPending && review.variables === "accept"} onClick={() => review.mutate("accept")}>Accept</Button>
      </>}>
      <div className="flex flex-col gap-5">
        <Reasons items={rec.reasons} />
        <TextAreaField label="Note" hint="Required when you dismiss. Kept with the recommendation for audit." rows={3} value={note} onChange={(e) => { setNote(e.target.value); setError(null); }} />
        {error && <p role="alert" className="t-small text-danger">{error}</p>}
      </div>
    </Dialog>
  );
}

function ReviewList({ kind }: { kind: StaffingKind }) {
  const { user } = useAuth();
  const [status, setStatus] = useState("proposed");
  const [reviewing, setReviewing] = useState<StaffingRecommendation | null>(null);
  const q = useQuery({ queryKey: ["staffing-recs", kind, status], queryFn: () => staffingApi.recommendations(kind, status || undefined) });
  return (
    <Panel title="Proposed for review" description="The person who proposes a suggestion cannot review it.">
      <div className="flex flex-col gap-4">
        <SelectField label="Show" className="max-w-60" value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All"
          options={Object.entries(REC_STATUS).map(([value, s]) => ({ value, label: s.label }))} />
        {q.isPending && <Skeleton className="h-24 w-full" />}
        {q.isError && <ErrorState error={q.error} />}
        {q.data?.length === 0 && <p className="t-small text-muted">Nothing here.</p>}
        <ul className="flex flex-col gap-3">
          {q.data?.map((r) => (
            <li key={r.id} className="enter flex flex-col gap-2 rounded-md border border-line bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="t-body font-[560]">{r.subject_label}</p>
                  <StatusPill tone={REC_STATUS[r.status]?.tone ?? "neutral"}>{REC_STATUS[r.status]?.label ?? r.status}</StatusPill>
                </div>
                <p className="t-small text-muted">
                  Proposed by {r.created_by} on {formatDateTime(r.created_at)}
                  {r.reviewed_by && `. ${r.status === "accepted" ? "Accepted" : "Dismissed"} by ${r.reviewed_by}${r.review_note ? `: “${r.review_note}”` : ""}`}
                </p>
              </div>
              {r.status === "proposed" && (r.created_by === user?.display_name
                // The server refuses a review by the proposer (four-eyes), so do not offer one.
                ? <p className="t-small text-muted">Another reviewer must decide</p>
                : <Button size="sm" onClick={() => setReviewing(r)}>Review</Button>)}
            </li>
          ))}
        </ul>
        {reviewing && <ReviewDialog rec={reviewing} onClose={() => setReviewing(null)} />}
      </div>
    </Panel>
  );
}
