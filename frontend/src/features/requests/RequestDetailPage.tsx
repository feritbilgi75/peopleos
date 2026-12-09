import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useParams } from "react-router";
import { ArrowLeft } from "lucide-react";
import { api, ApiError, type InstanceDetail } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { TextAreaField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { InstanceState } from "./RequestsPage";
import { RequestDocuments } from "./RequestDocuments";
import { ACTION_LABEL, DETAIL_ORIGIN, STATE_LABEL, type DetailOrigin, TASK_STATUS, formatDateTime, formatFieldValue } from "./labels";

function DecisionPanel({ d }: { d: InstanceDetail }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const task = d.tasks.find((t) => t.id === d.my_task_id);
  const decide = useMutation({
    mutationFn: (action: "approve" | "reject" | "complete") => api.decide(task!.id, action, comment),
    onSuccess: (inst, action) => {
      qc.invalidateQueries({ queryKey: ["request", d.instance.id] });
      qc.invalidateQueries({ queryKey: ["inbox"] });
      qc.invalidateQueries({ queryKey: ["summary"] });
      toast({ tone: "success", title: { approve: "Approved", reject: "Rejected", complete: "Marked as complete" }[action], body: `${inst.title} is now ${STATE_LABEL[inst.state]?.toLowerCase()}.` });
      setComment("");
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The decision could not be saved."),
  });
  if (!task) return null;
  const fulfil = task.kind === "fulfilment";
  return (
    <Panel title={fulfil ? "Your follow-up task" : "Your decision"} description={task.name}>
      <div className="flex flex-col gap-3">
        <TextAreaField
          label={fulfil ? "Note (optional)" : "Comment"}
          hint={fulfil ? undefined : "Required when you reject. The requester sees it."}
          rows={3}
          maxLength={500}
          value={comment}
          onChange={(e) => {
            setComment(e.target.value);
            setError(null);
          }}
        />
        {error && <p role="alert" className="t-small text-danger">{error}</p>}
        <div className="flex flex-wrap gap-2">
          {fulfil ? (
            <Button loading={decide.isPending} onClick={() => decide.mutate("complete")}>Mark as complete</Button>
          ) : (
            <>
              <Button loading={decide.isPending && decide.variables === "approve"} disabled={decide.isPending} onClick={() => decide.mutate("approve")}>Approve</Button>
              <Button
                variant="secondary"
                loading={decide.isPending && decide.variables === "reject"}
                disabled={decide.isPending}
                onClick={() => (comment.trim() ? decide.mutate("reject") : setError("Give a reason when you reject a request."))}
              >
                Reject
              </Button>
            </>
          )}
        </div>
      </div>
    </Panel>
  );
}

export function RequestDetailPage() {
  const id = Number(useParams().id);
  const from = (useLocation().state as { from?: string } | null)?.from;
  const origin = from && from in DETAIL_ORIGIN ? (from as DetailOrigin) : undefined;
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const q = useQuery({ queryKey: ["request", id], queryFn: () => api.requestDetail(id), enabled: Number.isFinite(id) });
  const cancel = useMutation({
    mutationFn: () => api.cancelRequest(id),
    onSuccess: () => {
      setConfirm(false);
      qc.invalidateQueries({ queryKey: ["request", id] });
      qc.invalidateQueries({ queryKey: ["requests"] });
      toast({ tone: "success", title: "Request cancelled" });
    },
    onError: (e) => {
      setConfirm(false);
      toast({ tone: "error", title: "Not cancelled", body: e instanceof ApiError ? e.message : undefined });
    },
  });
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  const i = d.instance;
  // Back goes to the list the user came from. Opened from a notification or a pasted link
  // there is no origin, so someone with a step on this request is an approver, not a requester.
  const back = DETAIL_ORIGIN[origin ?? (d.my_task_id ? "approvals" : "requests")];
  return (
    <div className="flex flex-col gap-6">
      <Link to={back.to} className="inline-flex w-fit items-center gap-1.5 t-small text-muted hover:text-ink">
        <ArrowLeft aria-hidden className="size-3.5" /> {back.label}
      </Link>
      <PageHeader
        title={i.title}
        description={`${i.definition_name}, requested by ${i.requester_name} on ${formatDateTime(i.created_at)}.`}
        actions={
          <div className="flex items-center gap-2">
            <InstanceState i={i} />
            {d.can_cancel && <Button variant="secondary" size="sm" onClick={() => setConfirm(true)}>Cancel request</Button>}
          </div>
        }
      />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="flex flex-col gap-8">
          <Panel title="Request">
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[180px_1fr]">
              {d.fields.map((f) => (
                <div key={f.name} className="contents">
                  <dt className="t-small text-muted">{f.label}</dt>
                  <dd className="t-body whitespace-pre-wrap">{formatFieldValue(f.type, d.payload[f.name], f.options)}</dd>
                </div>
              ))}
              {d.payload.days !== undefined && (
                <div className="contents">
                  <dt className="t-small text-muted">Working days</dt>
                  <dd className="t-body tabular">{String(d.payload.days)}</dd>
                </div>
              )}
            </dl>
          </Panel>
          <RequestDocuments d={d} />
          <Panel title="History" description="Every change, who made it and when. Kept for audit.">
            <ol className="relative flex flex-col gap-5 border-l border-line pl-5">
              {d.history.map((h, n) => (
                <li key={n} className="relative">
                  <span aria-hidden className="absolute -left-[25px] top-1.5 size-2.5 rounded-full border-2 border-surface bg-line-strong" />
                  <p className="t-body">
                    <span className="font-[560]">{ACTION_LABEL[h.action] ?? h.action}</span>{" "}
                    <span className="text-muted">by {h.actor}</span>
                  </p>
                  <p className="t-small text-muted tabular">{formatDateTime(h.at)}, now {STATE_LABEL[h.to_state]?.toLowerCase() ?? h.to_state}</p>
                  {h.comment && <p className="mt-1 rounded-sm bg-sunken px-3 py-2 t-small">“{h.comment}”</p>}
                </li>
              ))}
            </ol>
          </Panel>
        </div>
        {/* On narrow screens the decision and steps come first: that is what an approver needs. */}
        <div className="order-first flex flex-col gap-8 lg:order-none">
          <DecisionPanel d={d} />
          <Panel title="Steps">
            <ol className="flex flex-col gap-3">
              {d.tasks.map((t) => {
                const s = TASK_STATUS[t.status] ?? { label: t.status, tone: "neutral" as const };
                return (
                  <li key={t.id} className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="t-small font-[560]">{t.name}</p>
                      <p className="t-small text-muted">{t.decided_by ? `${t.decided_by}, ${formatDateTime(t.decided_at!)}` : t.assignee_label}</p>
                    </div>
                    <StatusPill tone={s.tone}>{s.label}</StatusPill>
                  </li>
                );
              })}
            </ol>
          </Panel>
        </div>
      </div>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title="Cancel this request?"
        body="Approvers are told it was withdrawn. You can send a new request at any time."
        confirmLabel="Cancel request"
        destructive
        busy={cancel.isPending}
        onConfirm={() => cancel.mutate()}
      />
    </div>
  );
}
