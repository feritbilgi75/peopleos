import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/Button";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";
import { recruitingApi, type MyInterview, type Recommendation } from "@/services/talent/recruiting";
import { CRITERIA, FormMessage, INTERVIEW_STATUS, KIND_LABEL, RECOMMENDATION, Status, errorText, formatDateTime } from "./shared";

const RECOMMENDATION_OPTIONS = [
  { value: "strong_yes", label: "Strong yes" },
  { value: "yes", label: "Yes" },
  { value: "no", label: "No" },
  { value: "strong_no", label: "Strong no" },
];

/** One rating per criterion, 1 to 5, as radio buttons that work with the arrow keys. */
function RatingRow({ label, value, onChange }: { label: string; value: number | null; onChange: (n: number) => void }) {
  return (
    <fieldset className="flex flex-wrap items-center justify-between gap-2">
      <legend className="float-left mr-4 t-body">{label}</legend>
      <div className="flex gap-1">
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n} className="relative">
            <input
              type="radio"
              name={label}
              value={n}
              checked={value === n}
              onChange={() => onChange(n)}
              className="peer sr-only"
              aria-label={`${label}: ${n} of 5`}
            />
            <span className="grid size-9 cursor-pointer place-items-center rounded-md border border-line-strong bg-surface t-body tabular hover:bg-sunken peer-checked:border-accent peer-checked:bg-accent-soft peer-checked:font-[600] peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent">
              {n}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function FeedbackForm({ interview }: { interview: MyInterview }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const [recommendation, setRecommendation] = useState("");
  const [notes, setNotes] = useState("");
  const send = useMutation({
    mutationFn: () => recruitingApi.submitFeedback(interview.id, { ratings, recommendation: recommendation as Recommendation, notes: notes.trim() }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["recruiting", "mine"] });
      toast({ tone: "success", title: "Feedback sent", body: interview.candidate_name });
    },
  });
  const ready = CRITERIA.every((c) => ratings[c.key]) && recommendation !== "";
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) send.mutate();
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-4 border-t border-line pt-4" aria-label={`Feedback for ${interview.candidate_name}`}>
      <p className="t-small text-muted measure">You can send feedback once. Other panelists cannot see it, and you cannot see theirs.</p>
      {CRITERIA.map((c) => (
        <RatingRow key={c.key} label={c.label} value={ratings[c.key] ?? null} onChange={(n) => setRatings((r) => ({ ...r, [c.key]: n }))} />
      ))}
      <SelectField label="Your recommendation" value={recommendation} onChange={(e) => setRecommendation(e.target.value)} placeholder="Choose one" options={RECOMMENDATION_OPTIONS} />
      <TextAreaField label="Comments" value={notes} onChange={(e) => setNotes(e.target.value)} rows={4} maxLength={2000} hint="Describe what you saw in the interview. Keep to job-related points." />
      {send.isError && <FormMessage>{errorText(send.error)}</FormMessage>}
      <div className="flex justify-end">
        <Button type="submit" loading={send.isPending} disabled={!ready}>Send feedback</Button>
      </div>
    </form>
  );
}

function InterviewCard({ interview: i }: { interview: MyInterview }) {
  return (
    <li className="enter flex flex-col gap-4 rounded-md border border-line bg-surface p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="t-heading">{i.candidate_name}</h2>
          <p className="t-body text-muted">{i.requisition_title}</p>
          <p className="t-small tabular text-muted">{KIND_LABEL[i.kind] ?? i.kind}, {formatDateTime(i.scheduled_at)}, {i.duration_min} minutes</p>
        </div>
        <Status map={INTERVIEW_STATUS} value={i.status} />
      </div>
      {i.required_skills.length > 0 && (
        <p className="t-small text-muted measure">Skills for this role: {i.required_skills.join(", ")}.</p>
      )}
      <details className="rounded-md border border-line px-3 py-2">
        <summary className="cursor-pointer t-body font-[520]">Read the CV text</summary>
        <p className="mt-2 whitespace-pre-wrap break-words t-body measure">{i.cv_text || "No CV text was added."}</p>
      </details>
      {i.my_feedback ? (
        <div className="flex flex-col gap-2 border-t border-line pt-4" role="status">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="t-body font-[560]">Your feedback was sent</p>
            <Status map={RECOMMENDATION} value={i.my_feedback.recommendation} />
          </div>
          <p className="t-small tabular text-muted">
            {CRITERIA.map((c) => `${c.label} ${i.my_feedback?.ratings[c.key] ?? "-"}`).join(", ")}, each of 5.
          </p>
          {i.my_feedback.notes && <p className="t-body measure">{i.my_feedback.notes}</p>}
        </div>
      ) : i.can_submit ? (
        <FeedbackForm interview={i} />
      ) : (
        <p className="border-t border-line pt-4 t-body text-muted">This interview was cancelled, so no feedback is needed.</p>
      )}
    </li>
  );
}

/** /recruiting/interviews: the interviews I am on the panel for, and my own feedback. */
export function InterviewsPage() {
  const q = useQuery({ queryKey: ["recruiting", "mine"], queryFn: recruitingApi.myInterviews });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Interviews" description="Interviews where you are on the panel. You see a short summary of the candidate and give your own feedback." />
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data?.length === 0 && <EmptyState title="No interviews for you">When HR puts you on a panel, the interview shows up here.</EmptyState>}
      {q.data && q.data.length > 0 && (
        <ul className="flex flex-col gap-4" aria-label="My interviews">
          {q.data.map((i) => <InterviewCard key={i.id} interview={i} />)}
        </ul>
      )}
    </div>
  );
}
