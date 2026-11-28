import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { analyticsApi, type RiskReviewInput } from "@/services/analytics/analytics";
import { ApiError } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { TextAreaField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";
import { fmtProb } from "./format";
import { BandPill, Guard, message, stagger, SyntheticNotice } from "./shared";

/** The same length rule as the server: a review without a real reason is not recorded. */
const NOTE_MIN = 10;
const NOTE_MAX = 1000;

const DECISIONS: { value: RiskReviewInput["decision"]; label: string; hint: string }[] = [
  { value: "agree", label: "I agree with the score", hint: "The factors fit what I know." },
  { value: "disagree", label: "I disagree with the score", hint: "It does not match what I know." },
  { value: "not_actionable", label: "Nothing to act on", hint: "It may be right, but there is nothing HR should do." },
];
const DECISION_LABEL = Object.fromEntries(DECISIONS.map((d) => [d.value, d.label]));

function ReviewForm({ employeeId }: { employeeId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [decision, setDecision] = useState<RiskReviewInput["decision"] | "">("");
  const [note, setNote] = useState("");
  const [errors, setErrors] = useState<{ decision?: string; note?: string }>({});
  const add = useMutation({
    mutationFn: (body: RiskReviewInput) => analyticsApi.addRiskReview(employeeId, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["analytics", "attrition", "score", employeeId] });
      toast({ tone: "success", title: "Review recorded", body: "Your note is kept with the score." });
      setDecision(""); setNote(""); setErrors({});
    },
    onError: (e) => setErrors({ note: message(e, "The review was not recorded.") }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const found: typeof errors = {};
    const text = note.trim();
    if (!decision) found.decision = "Choose one of the three.";
    if (text.length < NOTE_MIN) found.note = `Say why, in at least ${NOTE_MIN} characters.`;
    else if (text.length > NOTE_MAX) found.note = `Keep it to ${NOTE_MAX} characters.`;
    setErrors(found);
    if (!found.decision && !found.note) add.mutate({ decision: decision as RiskReviewInput["decision"], note: text });
  };
  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4" aria-label="Review this score">
      <fieldset className="flex flex-col gap-2" aria-describedby={errors.decision ? "decision-error" : undefined}>
        <legend className="t-small font-[550]">Your judgement</legend>
        {DECISIONS.map((d) => (
          <label key={d.value} className="flex cursor-pointer items-start gap-2.5 rounded-md px-1 py-1 hover:bg-sunken">
            <input type="radio" name="decision" value={d.value} checked={decision === d.value} onChange={() => { setDecision(d.value); setErrors((x) => ({ ...x, decision: undefined })); }} className="mt-1 size-4 accent-[var(--color-ink)]" />
            <span><span className="t-body">{d.label}</span><span className="block t-small text-muted">{d.hint}</span></span>
          </label>
        ))}
        {errors.decision && <p id="decision-error" role="alert" className="t-small text-danger">{errors.decision}</p>}
      </fieldset>
      <TextAreaField label="Why" rows={4} value={note} onChange={(e) => { setNote(e.target.value); setErrors((x) => ({ ...x, note: undefined })); }}
        hint={`Required. ${note.trim().length} of ${NOTE_MAX} characters, at least ${NOTE_MIN}.`} error={errors.note} />
      <Button type="submit" className="w-fit" loading={add.isPending}>Record review</Button>
    </form>
  );
}

function Detail({ employeeId }: { employeeId: number }) {
  const q = useQuery({ queryKey: ["analytics", "attrition", "score", employeeId], queryFn: () => analyticsApi.riskScore(employeeId), retry: false });
  const back = (
    <Link to="/analytics/attrition" className="inline-flex w-fit items-center gap-1.5 t-small text-accent hover:underline">
      <ArrowLeft aria-hidden className="size-4" /> Attrition risk
    </Link>
  );
  if (q.isPending) return <div className="flex flex-col gap-4">{back}<SyntheticNotice /><Skeleton className="h-8 w-64" /><Skeleton className="h-64 w-full" /></div>;
  if (q.isError) return <div className="flex flex-col gap-4">{back}<SyntheticNotice /><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  const d = q.data;
  const reasons = d.factors.slice(0, 3);
  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader title={d.name} description={<span className="inline-flex flex-wrap items-center gap-2">Score {fmtProb(d.probability)} <BandPill band={d.band} />{d.model_auc !== null && <span className="t-small text-muted">Model test AUC {d.model_auc.toFixed(2)}</span>}</span>} />
      <SyntheticNotice text={d.notice} />
      <div role="note" className="enter rounded-md border border-line bg-surface px-4 py-3">
        <p className="t-body font-[600]">This is not a decision</p>
        <p className="t-small text-muted measure">{d.human_decision}</p>
        <p className="mt-2 t-small text-muted measure">{d.fairness_note}</p>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Three biggest reasons" description="What pushed this score up or down, in words. They describe the model, not the person.">
          {reasons.length === 0 ? <p className="t-small text-muted">The model gave no reasons for this score.</p> : (
            <ol className="flex flex-col divide-y divide-line">
              {reasons.map((f, i) => (
                <li key={f.feature} className="enter enter-stagger py-3 first:pt-0 last:pb-0" style={stagger(i)}>
                  <p className="t-body font-[560]">{f.label} <span className="t-small font-normal text-muted">{f.contribution > 0 ? "raises the score" : f.contribution < 0 ? "lowers the score" : "has no effect"}</span></p>
                  <p className="t-small text-muted">{f.text}</p>
                </li>
              ))}
            </ol>
          )}
          {d.suggested_action && <p className="mt-4 t-small text-muted measure">A conversation starter, not an instruction: {d.suggested_action}</p>}
        </Panel>
        <Panel title="Record your review" description="Your judgement comes first. Nothing happens automatically either way.">
          <ReviewForm employeeId={employeeId} />
        </Panel>
      </div>
      <Panel title="Review history">
        {d.reviews.length === 0 ? <p className="t-small text-muted">No one has reviewed this score yet.</p> : (
          <ul className="flex flex-col divide-y divide-line">
            {d.reviews.map((r, i) => (
              <li key={r.id} className="enter enter-stagger py-3 first:pt-0 last:pb-0" style={stagger(i)}>
                <p className="t-body font-[560]">{DECISION_LABEL[r.decision] ?? r.decision}</p>
                <p className="t-body">{r.note}</p>
                <p className="t-small text-muted">Reviewer {r.reviewer_user_id}, {new Date(r.created_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}, model {r.model_run_id}</p>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

function Employee() {
  const { employeeId = "" } = useParams();
  const id = Number(employeeId);
  if (!Number.isInteger(id) || id < 1) return <ErrorState error={new ApiError(404, "not_found", "This address does not point to a person.")} />;
  return <Detail employeeId={id} />;
}

/** /analytics/attrition/:employeeId (MODULE3_PLAN.md 3.3). Only a role with attrition:read; the page checks as well as the router. */
export function AttritionEmployeePage() {
  return (
    <Guard all={["attrition:read"]}>
      <Employee />
    </Guard>
  );
}
