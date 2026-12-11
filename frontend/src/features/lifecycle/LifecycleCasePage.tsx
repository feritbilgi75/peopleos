import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowLeft, Check, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import {
  lifecycleApi,
  type CaseDetail,
  type CaseKind,
  type DocumentStatus,
  type LifecycleDocument,
  type LifecycleTask,
} from "@/services/talent/lifecycle";
import { FileList } from "./AccessAndFiles";
import { SignInSection } from "./SignInSection";
import { AssignDialog, TaskLine } from "./TaskParts";
import {
  CATEGORY_LABEL,
  CaseStatusPill,
  DATE_LABEL,
  DOCUMENT_LABEL,
  DocumentStatusPill,
  EXIT_REASON_LABEL,
  FormMessage,
  KEY,
  KIND_LABEL,
  NoteDialog,
  Progress,
  documentOptions,
  errorText,
  formatDate,
  useRefresh,
} from "./shared";

function groupByOwner(tasks: LifecycleTask[]): [string, LifecycleTask[]][] {
  const groups = new Map<string, LifecycleTask[]>();
  for (const t of tasks) groups.set(t.assignee_name, [...(groups.get(t.assignee_name) ?? []), t]);
  return [...groups.entries()];
}

function DocumentRow({ doc }: { doc: LifecycleDocument }) {
  const toast = useToast();
  const refresh = useRefresh();
  const [waiving, setWaiving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = useMutation({
    mutationFn: (v: { status: DocumentStatus; note?: string }) => lifecycleApi.setDocumentStatus(doc.id, v.status, v.note ?? ""),
    onSuccess: () => {
      setWaiving(false);
      setError(null);
      refresh();
      toast({ tone: "success", title: "Document updated" });
    },
    onError: (e) => {
      setError(errorText(e));
      toast({ tone: "error", title: "Could not update the document", body: errorText(e) });
    },
  });
  const name = DOCUMENT_LABEL[doc.document_type] ?? doc.document_type;
  return (
    <li className="enter flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3">
      <div className="min-w-0 flex-1">
        <p className="font-[550]">{name}</p>
        <p className="t-small text-muted">
          Due {formatDate(doc.due_date)}
          {doc.checked_at ? ` · checked ${formatDate(doc.checked_at)}` : ""}
        </p>
        {doc.note && <p className="t-small text-ink">Note: {doc.note}</p>}
        <FileList files={doc.files ?? []} target={{ kind: "document", id: doc.id }} canAttach={!!doc.can_attach} label={name} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <DocumentStatusPill status={doc.status} />
        {doc.can_update && (
          <SelectField
            label={`Set status of ${name}`}
            className="w-40 [&>label]:sr-only"
            value={doc.status}
            onChange={(e) => {
              const next = e.target.value as DocumentStatus;
              if (next === "waived") setWaiving(true);
              else set.mutate({ status: next });
            }}
            options={documentOptions}
          />
        )}
      </div>
      {waiving && (
        <NoteDialog
          open
          onOpenChange={(o) => !o && setWaiving(false)}
          title="Waive this document"
          description={name}
          label="Why is it not needed?"
          confirmLabel="Waive document"
          busy={set.isPending}
          error={error}
          onSubmit={(note) => set.mutate({ status: "waived", note })}
        />
      )}
    </li>
  );
}

function Summary({ c }: { c: CaseDetail }) {
  const s = c.summary;
  const kind = s.kind as CaseKind;
  return (
    <dl className="enter grid gap-x-8 gap-y-3 rounded-md border border-line bg-surface px-5 py-4 sm:grid-cols-2 lg:grid-cols-4">
      <div>
        <dt className="t-small text-muted">Status</dt>
        <dd className="mt-1"><CaseStatusPill status={s.status} /></dd>
      </div>
      <div>
        <dt className="t-small text-muted">{DATE_LABEL[kind]}</dt>
        <dd className="tabular font-[550]">{formatDate(s.effective_date)}</dd>
      </div>
      <div>
        <dt className="t-small text-muted">Progress</dt>
        <dd className="mt-1"><Progress done={s.progress_done} total={s.progress_total} text={s.progress_text} /></dd>
      </div>
      <div>
        <dt className="t-small text-muted">{kind === "offboarding" ? "Reason" : "Line manager"}</dt>
        <dd className="font-[550]">
          {kind === "offboarding" ? (c.exit_reason ? EXIT_REASON_LABEL[c.exit_reason] ?? c.exit_reason : "Not given") : (c.manager_name ?? "Not set")}
        </dd>
      </div>
      {c.view_level === "full" && kind === "offboarding" && (
        <div>
          <dt className="t-small text-muted">Line manager</dt>
          <dd className="font-[550]">{c.manager_name ?? "Not set"}</dd>
        </div>
      )}
      {s.template_name && (
        <div>
          <dt className="t-small text-muted">Checklist</dt>
          <dd>{s.template_name}{c.template_version ? ` (version ${c.template_version})` : ""}</dd>
        </div>
      )}
      {c.created_by_name && (
        <div>
          <dt className="t-small text-muted">Opened by</dt>
          <dd>{c.created_by_name}</dd>
        </div>
      )}
      {c.decided_by_name && (
        <div>
          <dt className="t-small text-muted">Decided by</dt>
          <dd>{c.decided_by_name}{c.decided_at ? `, ${formatDate(c.decided_at)}` : ""}</dd>
        </div>
      )}
    </dl>
  );
}

function ApprovalBox({ c, onDone }: { c: CaseDetail; onDone: () => void }) {
  const toast = useToast();
  const refresh = useRefresh();
  const [rejecting, setRejecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = c.summary.id;
  const kind = c.summary.kind as CaseKind;
  const after = useMutation({
    mutationFn: (what: "submit" | "approve" | "cancel") => lifecycleApi[what](id),
    onSuccess: (_r, what) => {
      refresh();
      onDone();
      toast({
        tone: "success",
        title: what === "submit" ? "Sent for approval" : what === "approve" ? "Case approved" : "Case cancelled",
        body: what === "approve" ? "The tasks are now open for their owners." : undefined,
      });
    },
    onError: (e) => setError(errorText(e)),
  });
  const reject = useMutation({
    mutationFn: (reason: string) => lifecycleApi.reject(id, reason),
    onSuccess: () => {
      setRejecting(false);
      refresh();
      toast({ tone: "success", title: "Case rejected" });
    },
    onError: (e) => setError(errorText(e)),
  });
  const effect =
    kind === "offboarding"
      ? "Approval opens the leaver checklist and ends the person's employment record on the last working day."
      : "Approval creates the employee record, opens the joiner checklist and the access requests.";
  if (c.summary.status === "draft" && c.can_submit) {
    return (
      <section className="enter flex flex-col gap-3 rounded-md border border-line bg-surface px-5 py-4" aria-labelledby="approval">
        <h2 id="approval" className="t-heading">Ready to send?</h2>
        <p className="t-body text-muted measure">
          A second HR user approves the case. You cannot approve a case you opened. {effect}
        </p>
        {error && <FormMessage>{error}</FormMessage>}
        <div className="flex gap-2">
          <Button loading={after.isPending} onClick={() => after.mutate("submit")}>Send for approval</Button>
          {c.can_cancel && <Button variant="ghost" onClick={() => after.mutate("cancel")}>Cancel case</Button>}
        </div>
      </section>
    );
  }
  if (c.summary.status === "pending_approval") {
    return (
      <section className="enter flex flex-col gap-3 rounded-md border border-line bg-surface px-5 py-4" aria-labelledby="approval">
        <h2 id="approval" className="t-heading">Waiting for a second HR user</h2>
        <p className="t-body text-muted measure">
          {c.can_approve ? effect : "The person who opened this case cannot approve it. Another HR user needs to."}
        </p>
        {error && <FormMessage>{error}</FormMessage>}
        <div className="flex flex-wrap gap-2">
          {c.can_approve && (
            <>
              <Button loading={after.isPending} onClick={() => after.mutate("approve")}><Check aria-hidden className="size-4" />Approve</Button>
              <Button variant="secondary" onClick={() => { setError(null); setRejecting(true); }}><X aria-hidden className="size-4" />Reject</Button>
            </>
          )}
          {c.can_cancel && <Button variant="ghost" onClick={() => after.mutate("cancel")}>Cancel case</Button>}
        </div>
        {rejecting && (
          <NoteDialog
            open
            onOpenChange={(o) => !o && setRejecting(false)}
            title="Reject this case"
            description={c.summary.person_name}
            label="Reason"
            hint="Everyone who opened the case sees it."
            confirmLabel="Reject case"
            minLength={3}
            busy={reject.isPending}
            error={error}
            onSubmit={(reason) => reject.mutate(reason)}
          />
        )}
      </section>
    );
  }
  return null;
}

/** /lifecycle/:id: one case with its approval, tasks by owner, documents and access. */
export function LifecycleCasePage() {
  const { id } = useParams();
  const caseId = Number(id);
  const navigate = useNavigate();
  const toast = useToast();
  const refresh = useRefresh();
  const [assigning, setAssigning] = useState<LifecycleTask | null>(null);
  const [closing, setClosing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const detail = useQuery({ queryKey: [...KEY, "case", caseId], queryFn: () => lifecycleApi.getCase(caseId), enabled: Number.isInteger(caseId) });
  const close = useMutation({
    mutationFn: () => lifecycleApi.complete(caseId),
    onSuccess: () => {
      setClosing(false);
      refresh();
      toast({ tone: "success", title: "Case closed" });
    },
    onError: (e) => {
      setClosing(false);
      setError(errorText(e));
    },
  });
  const cancel = useMutation({
    mutationFn: () => lifecycleApi.cancel(caseId),
    onSuccess: () => {
      refresh();
      toast({ tone: "success", title: "Case cancelled" });
    },
    onError: (e) => setError(errorText(e)),
  });
  const back = (
    <Link to="/lifecycle" className="inline-flex items-center gap-1.5 t-small text-muted hover:text-ink">
      <ArrowLeft aria-hidden className="size-4" />All cases
    </Link>
  );
  if (detail.isPending) {
    return (
      <div className="flex flex-col gap-6">
        {back}
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-48 w-full" />
      </div>
    );
  }
  if (detail.isError) {
    return (
      <div className="flex flex-col gap-6">
        {back}
        <ErrorState error={detail.error} onRetry={() => void detail.refetch()} />
      </div>
    );
  }
  const c = detail.data;
  const kind = c.summary.kind as CaseKind;
  const full = c.view_level === "full";
  const groups = groupByOwner(c.tasks);
  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader
        title={c.summary.person_name}
        description={[KIND_LABEL[kind], c.summary.job_title, c.summary.department_name].filter(Boolean).join(" · ")}
        actions={
          c.summary.status === "active" && c.can_cancel ? (
            <Button variant="ghost" loading={cancel.isPending} onClick={() => cancel.mutate()}>Cancel case</Button>
          ) : undefined
        }
      />
      <Summary c={c} />
      {error && <FormMessage>{error}</FormMessage>}
      {c.summary.status === "rejected" && c.rejection_reason && (
        <FormMessage>Rejected: {c.rejection_reason}</FormMessage>
      )}
      {c.termination_applied && (
        <p className="enter rounded-md border border-line bg-sunken px-4 py-3 t-body">
          The employment record is closed. The person no longer appears in the directory search.
        </p>
      )}
      <ApprovalBox c={c} onDone={() => setError(null)} />
      {c.sign_in && kind === "onboarding" && c.summary.status !== "draft" && c.summary.status !== "pending_approval" && (
        <SignInSection caseId={caseId} signIn={c.sign_in} onboarding />
      )}

      {c.planned.length > 0 && (
        <section className="enter flex flex-col gap-2" aria-labelledby="planned">
          <div>
            <h2 id="planned" className="t-heading">What opens after approval</h2>
            <p className="t-small text-muted measure">The checklist this case will use. Due dates count from the {DATE_LABEL[kind].toLowerCase()} date.</p>
          </div>
          <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface px-4">
            {c.planned.map((p, i) => (
              <li key={i} className="flex flex-wrap items-baseline justify-between gap-2 py-2.5">
                <span className="font-[550]">{p.document_type ? (DOCUMENT_LABEL[p.document_type] ?? p.title) : p.title}</span>
                <span className="t-small text-muted">{CATEGORY_LABEL[p.category] ?? p.category} · {p.owner_label} · due {formatDate(p.due_date)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {c.summary.status !== "draft" && c.summary.status !== "pending_approval" && (
        <section className="flex flex-col gap-3" aria-labelledby="tasks">
          <h2 id="tasks" className="t-heading">{full ? "Tasks by owner" : "Your tasks in this case"}</h2>
          {groups.length === 0 && <EmptyState title="No tasks">This case has no tasks.</EmptyState>}
          {groups.map(([owner, list]) => (
            <div key={owner} className="enter rounded-md border border-line bg-surface px-4">
              <h3 className="border-b border-line py-2.5 t-small font-[600] text-muted">
                {owner} <span className="tabular">({list.filter((t) => t.status === "done" || t.status === "skipped").length} of {list.length} done)</span>
              </h3>
              <ul className="flex flex-col divide-y divide-line">
                {list.map((t) => (
                  <TaskLine key={`${t.id}-${t.status}`} task={t} onAssign={c.can_assign ? setAssigning : undefined} />
                ))}
              </ul>
            </div>
          ))}
        </section>
      )}

      {c.documents.length > 0 && (
        <section className="enter flex flex-col gap-3" aria-labelledby="documents">
          <div>
            <h2 id="documents" className="t-heading">Documents</h2>
            <p className="t-small text-muted measure">PeopleOS tracks the status only. The files stay in the employee file.</p>
          </div>
          <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface px-4">
            {c.documents.map((d) => <DocumentRow key={`${d.id}-${d.status}`} doc={d} />)}
          </ul>
        </section>
      )}

      {c.access.length > 0 && (
        <section className="enter flex flex-col gap-3" aria-labelledby="access">
          <div>
            <h2 id="access" className="t-heading">Access</h2>
            <p className="t-small text-muted measure">
              {c.tasks.some((t) => t.access_request?.mode === "webhook")
                ? "Each line follows a task. PeopleOS sends each change to the company's access service and shows its answer on the task; a failed request can be sent again."
                : "Each line follows a task. For these systems PeopleOS records who confirmed the change; it does not change the real system."}{" "}
              The PeopleOS sign-in is different: it closes by itself, with every open session, when the job ends.
            </p>
          </div>
          <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface px-4">
            {c.access.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                <span className="font-[550]">{a.system_name}</span>
                {a.automatic ? (
                  <span className="inline-flex items-center gap-3">
                    <span className="t-small text-muted">Revoked automatically {formatDate(a.revoked_at)}</span>
                    <StatusPill tone={a.status === "revoked" ? "success" : "warning"}>
                      {a.status === "revoked" ? "PeopleOS access revoked" : "PeopleOS access active"}
                    </StatusPill>
                  </span>
                ) : (
                <span className="inline-flex items-center gap-3">
                  <span className="t-small text-muted">
                    {a.status === "revoked"
                      ? `Removed ${formatDate(a.revoked_at)}`
                      : a.granted_at
                        ? `Given ${formatDate(a.granted_at)}`
                        : a.status === "active"
                          ? "In place before this case"
                          : "Not given yet"}
                  </span>
                  <StatusPill tone={a.status === "active" ? "warning" : a.status === "revoked" ? "success" : "neutral"}>
                    {a.status === "active" ? "Access active" : a.status === "revoked" ? "Access removed" : "Requested"}
                  </StatusPill>
                </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {c.summary.status === "active" && c.can_assign && (
        <section className="enter flex flex-col gap-3 rounded-md border border-line bg-surface px-5 py-4" aria-labelledby="closing">
          <h2 id="closing" className="t-heading">Closing the case</h2>
          <p className="t-body text-muted measure">
            {c.blocker_message ? `Before you can close it: ${c.blocker_message}` : "Every task and document is settled. You can close the case."}
          </p>
          <div>
            <Button disabled={!c.can_complete} onClick={() => setClosing(true)}>Close case</Button>
          </div>
        </section>
      )}
      <ConfirmDialog
        open={closing}
        onOpenChange={setClosing}
        title="Close this case?"
        body={
          kind === "offboarding" && !c.termination_applied
            ? "Closing ends the person's employment record on the last working day."
            : "Closing marks the case as completed. It cannot be reopened."
        }
        confirmLabel="Close case"
        busy={close.isPending}
        onConfirm={() => close.mutate()}
      />
      {assigning && <AssignDialog task={assigning} onClose={() => setAssigning(null)} />}
      {c.summary.status === "cancelled" && (
        <p className="t-body text-muted">This case was cancelled. <button className="underline" onClick={() => navigate("/lifecycle")}>Back to all cases</button></p>
      )}
    </div>
  );
}
