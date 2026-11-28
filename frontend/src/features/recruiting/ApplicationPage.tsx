import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { ArrowRightLeft, CalendarPlus, Gavel } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { MenuContent, MenuItem, MenuRoot, MenuTrigger } from "@/components/ui/Menu";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { recruitingApi, type Application, type Feedback, type Stage } from "@/services/talent/recruiting";
import { DecisionDialog, ScheduleInterviewDialog } from "./InterviewDialogs";
import { ReasonDialog } from "./ReasonDialog";
import { ScreeningPanel } from "./ScreeningPanel";
import {
  CRITERIA, INTERVIEW_STATUS, KIND_LABEL, RECOMMENDATION, SOURCE_LABEL, STAGE, Status, errorText, formatDate, formatDateTime,
} from "./shared";

function InterviewsPanel({ app, canCancel, onSchedule, onCancel, cancelling }: { app: Application; canCancel: boolean; onSchedule: (() => void) | null; onCancel: (id: number) => void; cancelling: boolean }) {
  return (
    <Panel
      title="Interviews"
      description="Panelists give structured feedback for their own interview only."
      actions={onSchedule ? <Button variant="secondary" size="sm" onClick={onSchedule}><CalendarPlus aria-hidden className="size-4" />Schedule</Button> : undefined}
    >
      {app.interviews.length === 0 ? (
        <p className="t-body text-muted">
          {app.stage === "interview" ? "No interview is scheduled yet." : "Interviews can be scheduled once the application reaches the interview stage."}
        </p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {app.interviews.map((i) => (
            <li key={i.id} className="enter flex flex-wrap items-start justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="t-body font-[560]">{KIND_LABEL[i.kind] ?? i.kind}</p>
                <p className="t-small tabular text-muted">{formatDateTime(i.scheduled_at)}, {i.duration_min} minutes</p>
                <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1" aria-label="Panel">
                  {i.panelists.map((p) => (
                    <li key={p.employee_id} className="t-small">
                      {p.name}
                      <span className="text-muted">{p.submitted ? ", feedback given" : ", feedback pending"}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="flex items-center gap-2">
                <Status map={INTERVIEW_STATUS} value={i.status} />
                {canCancel && i.status === "scheduled" && (
                  <Button variant="ghost" size="sm" loading={cancelling} aria-label={`Cancel the ${KIND_LABEL[i.kind] ?? i.kind}`} onClick={() => onCancel(i.id)}>Cancel</Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function FeedbackPanel({ items }: { items: Feedback[] }) {
  return (
    <Panel title="Panel feedback" description="Structured ratings and a recommendation from each panelist. It is advice for the hiring decision.">
      <ul className="flex flex-col divide-y divide-line">
        {items.map((f) => (
          <li key={f.id} className="enter flex flex-col gap-2 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="t-body font-[560]">{f.panelist_name}</p>
              <Status map={RECOMMENDATION} value={f.recommendation} />
            </div>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
              {CRITERIA.map((c) => (
                <div key={c.key}>
                  <dt className="t-small text-muted">{c.label}</dt>
                  <dd className="t-body tabular">{f.ratings[c.key] ?? "-"} of 5</dd>
                </div>
              ))}
            </dl>
            {f.notes && <p className="t-body measure">{f.notes}</p>}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/** /recruiting/applications/:id: the candidate, CV, screening reasons, interviews, feedback and decision. */
export function ApplicationPage() {
  const { id } = useParams();
  const appId = Number(id);
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [scheduling, setScheduling] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [ending, setEnding] = useState<Stage | null>(null);

  const q = useQuery({ queryKey: ["recruiting", "application", appId], queryFn: () => recruitingApi.application(appId), enabled: Number.isFinite(appId) });
  const hasInterviews = (q.data?.interviews.length ?? 0) > 0;
  const feedback = useQuery({ queryKey: ["recruiting", "feedback", appId], queryFn: () => recruitingApi.feedbackFor(appId), enabled: hasInterviews });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["recruiting"] });
  const failed = (title: string) => (e: unknown) => toast({ tone: "error", title, body: errorText(e) });

  const screen = useMutation({ mutationFn: () => recruitingApi.screen(appId), onSuccess: () => { refresh(); toast({ tone: "success", title: "Screening done" }); } });
  const move = useMutation({
    mutationFn: (v: { stage: Stage; reason?: string }) => recruitingApi.moveStage(appId, v.stage, v.reason),
    onSuccess: (a) => { refresh(); setEnding(null); toast({ tone: "success", title: `Moved to ${STAGE[a.stage]?.label.toLowerCase() ?? a.stage}` }); },
    onError: failed("Could not move the candidate"),
  });
  const cancelInterview = useMutation({
    mutationFn: (interviewId: number) => recruitingApi.cancelInterview(interviewId),
    onSuccess: () => { refresh(); toast({ tone: "success", title: "Interview cancelled" }); },
    onError: failed("Could not cancel the interview"),
  });

  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const a = q.data;
  const steps = a.allowed_moves.filter((s) => s !== "rejected" && s !== "withdrawn");
  const canEnd = a.allowed_moves.includes("rejected") || a.allowed_moves.includes("withdrawn");

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={a.applicant_name}
        description={
          <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1">
            <Status map={STAGE} value={a.stage} />
            <Link to={`/recruiting/requisitions/${a.requisition_id}`} className="text-accent hover:underline">{a.requisition_title}</Link>
          </span>
        }
        actions={
          <>
            {a.can_move && (
              <MenuRoot>
                <MenuTrigger asChild>
                  <Button variant="secondary"><ArrowRightLeft aria-hidden className="size-4" />Move</Button>
                </MenuTrigger>
                <MenuContent>
                  {steps.map((s) => <MenuItem key={s} onSelect={() => move.mutate({ stage: s as Stage })}>Move to {STAGE[s]?.label.toLowerCase() ?? s}</MenuItem>)}
                  {canEnd && a.allowed_moves.includes("rejected") && <MenuItem danger onSelect={() => setEnding("rejected")}>Reject…</MenuItem>}
                  {canEnd && a.allowed_moves.includes("withdrawn") && <MenuItem onSelect={() => setEnding("withdrawn")}>Mark as withdrawn…</MenuItem>}
                </MenuContent>
              </MenuRoot>
            )}
            {can("recruit:decide") && a.can_decide && <Button onClick={() => setDeciding(true)}><Gavel aria-hidden className="size-4" />Record decision</Button>}
          </>
        }
      />

      {a.decision && (
        <div role="status" className="enter rounded-md border border-line bg-surface px-4 py-3">
          <p className="t-body font-[560]">
            {a.decision.outcome === "hire" ? "Hired" : "Rejected"} on {formatDate(a.decision.decided_at)}
            {a.decision.start_date && `, starts ${formatDate(a.decision.start_date)}`}
          </p>
          <p className="t-body text-muted measure">{a.decision.reason}</p>
        </div>
      )}
      {a.stage === "offer" && !a.decision && <StatusPill tone="warning">Waiting for the hiring decision</StatusPill>}

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex min-w-0 flex-col gap-6">
          <ScreeningPanel screening={a.screening} canRun={a.can_screen} running={screen.isPending} error={screen.isError ? screen.error : null} onRun={() => screen.mutate()} />
          <InterviewsPanel
            app={a}
            canCancel={can("recruit:manage")}
            cancelling={cancelInterview.isPending}
            onCancel={(i) => cancelInterview.mutate(i)}
            onSchedule={a.can_schedule ? () => setScheduling(true) : null}
          />
          {hasInterviews && feedback.isError && <ErrorState error={feedback.error} onRetry={() => void feedback.refetch()} />}
          {feedback.data && feedback.data.length > 0 && <FeedbackPanel items={feedback.data} />}
          {feedback.data?.length === 0 && (
            <EmptyState title="No feedback yet">Feedback appears here after panelists submit it.</EmptyState>
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <Panel title="Candidate">
            <dl className="grid gap-3">
              <div><dt className="t-small text-muted">Applied</dt><dd className="t-body">{formatDate(a.applied_at)}</dd></div>
              {a.candidate && <div><dt className="t-small text-muted">Source</dt><dd className="t-body">{SOURCE_LABEL[a.candidate.source] ?? a.candidate.source}</dd></div>}
              {a.candidate?.email && <div><dt className="t-small text-muted">E-mail</dt><dd className="t-body break-all">{a.candidate.email}</dd></div>}
            </dl>
          </Panel>
          <Panel title="CV text" description="Plain text. No file is stored.">
            {a.cv_text ? <p className="whitespace-pre-wrap break-words t-body measure">{a.cv_text}</p> : <p className="t-body text-muted">No CV text was added.</p>}
          </Panel>
          <Panel title="History">
            <ol className="flex flex-col gap-3">
              {a.history.map((h) => (
                <li key={`${h.at}-${h.to_stage}`} className="t-body">
                  <span className="font-[560]">{STAGE[h.to_stage]?.label ?? h.to_stage}</span>
                  <span className="block t-small text-muted tabular">{formatDateTime(h.at)}</span>
                  {h.reason && <span className="block t-small text-muted">{h.reason}</span>}
                </li>
              ))}
            </ol>
          </Panel>
        </div>
      </div>

      {a.can_schedule && (
        <ScheduleInterviewDialog
          key={scheduling ? "s-open" : "s-closed"}
          applicationId={a.id}
          open={scheduling}
          onOpenChange={setScheduling}
          onDone={() => { setScheduling(false); refresh(); toast({ tone: "success", title: "Interview scheduled" }); }}
        />
      )}
      {can("recruit:decide") && a.can_decide && (
        <DecisionDialog
          key={deciding ? "d-open" : "d-closed"}
          applicationId={a.id}
          applicantName={a.applicant_name}
          open={deciding}
          onOpenChange={setDeciding}
          onDone={() => { setDeciding(false); toast({ tone: "success", title: "Decision recorded" }); }}
        />
      )}
      <ReasonDialog
        key={ending ?? "none"}
        open={ending !== null}
        onOpenChange={(o) => !o && setEnding(null)}
        title={ending === "rejected" ? `Reject ${a.applicant_name}` : `Mark ${a.applicant_name} as withdrawn`}
        description="This ends the application. It cannot be undone. The reason stays in the history."
        confirmLabel={ending === "rejected" ? "Reject" : "Mark as withdrawn"}
        destructive={ending === "rejected"}
        busy={move.isPending}
        error={move.isError && ending ? move.error : null}
        onSubmit={(reason) => ending && move.mutate({ stage: ending, reason })}
      />
    </div>
  );
}
