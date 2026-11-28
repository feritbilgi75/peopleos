import { Fragment, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import { Check, ChevronDown, Pencil, Send, UserPlus, X } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog, Dialog } from "@/components/ui/Dialog";
import { MenuContent, MenuItem, MenuRoot, MenuSeparator, MenuTrigger } from "@/components/ui/Menu";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";
import { recruitingApi, type Requisition } from "@/services/talent/recruiting";
import { AddApplicationDialog } from "./AddApplicationDialog";
import { PipelineBoard, type MoveRequest } from "./PipelineBoard";
import { ReasonDialog } from "./ReasonDialog";
import { RequisitionForm } from "./RequisitionForm";
import { REQUISITION_STATUS, Status, errorText, formatDate } from "./shared";

type NewStatus = "open" | "on_hold" | "closed" | "cancelled";

const STATUS_ACTIONS: Record<string, { to: NewStatus; label: string; destructive?: boolean }[]> = {
  open: [
    { to: "on_hold", label: "Put on hold" },
    { to: "closed", label: "Close the requisition", destructive: true },
    { to: "cancelled", label: "Cancel the requisition", destructive: true },
  ],
  on_hold: [
    { to: "open", label: "Reopen" },
    { to: "closed", label: "Close the requisition", destructive: true },
    { to: "cancelled", label: "Cancel the requisition", destructive: true },
  ],
  draft: [{ to: "cancelled", label: "Cancel the requisition", destructive: true }],
  pending: [{ to: "cancelled", label: "Cancel the requisition", destructive: true }],
};

const VISIBILITY: Record<string, string> = {
  external: "Outside candidates",
  internal: "Employees only",
  both: "Employees and outside candidates",
};

function Facts({ r }: { r: Requisition }) {
  const rows: [string, string][] = [
    ["Department", r.department_name],
    ["Hiring manager", r.hiring_manager_name],
    ["Position", r.position_title ?? "Not linked to a position"],
    ["Hired", `${r.hired_count} of ${r.headcount}`],
    ["Open to", VISIBILITY[r.visibility] ?? r.visibility],
    ["Opened", r.opened_at ? formatDate(r.opened_at) : "Not opened yet"],
  ];
  return (
    <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt className="t-small text-muted">{k}</dt>
          <dd className="t-body font-[520]">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Terms({ r }: { r: Requisition }) {
  return (
    <Panel title="What the screening looks for" description="Each skill counts by its weight. A required skill only adds a note. It never rejects anyone.">
      <ul className="flex flex-col divide-y divide-line" aria-label="Skills">
        {r.skills.map((s) => (
          <li key={s.skill_key} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span className="t-body font-[520]">{s.skill_name}{s.required && <span className="ml-2 t-small font-normal text-muted">Required</span>}</span>
            <span className="t-small tabular text-muted">Level {s.min_level} of 5, weight {s.weight} of 5</span>
          </li>
        ))}
        {r.keywords.map((k) => (
          <li key={k.term} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span className="t-body font-[520]">“{k.term}”<span className="ml-2 t-small font-normal text-muted">Keyword</span></span>
            <span className="t-small tabular text-muted">Weight {k.weight} of 5</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/** /recruiting/requisitions/:id: the requisition, its approval, and its pipeline board. */
export function RequisitionPage() {
  const { id } = useParams();
  const reqId = Number(id);
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [sendingBack, setSendingBack] = useState(false);
  const [confirm, setConfirm] = useState<{ to: NewStatus; label: string } | null>(null);
  const [ending, setEnding] = useState<MoveRequest | null>(null);

  const q = useQuery({ queryKey: ["recruiting", "pipeline", reqId], queryFn: () => recruitingApi.pipeline(reqId), enabled: Number.isFinite(reqId) });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["recruiting"] });
  const failed = (title: string) => (e: unknown) => toast({ tone: "error", title, body: errorText(e) });

  const act = useMutation({
    mutationFn: (kind: "submit" | "approve") => (kind === "submit" ? recruitingApi.submitRequisition(reqId) : recruitingApi.approveRequisition(reqId)),
    onSuccess: (r, kind) => {
      refresh();
      toast({ tone: "success", title: kind === "submit" ? "Sent to HR for approval" : "Requisition approved", body: r.title });
    },
    onError: failed("Could not save the change"),
  });
  const sendBack = useMutation({
    mutationFn: (reason: string) => recruitingApi.rejectRequisition(reqId, reason),
    onSuccess: (r) => {
      refresh();
      setSendingBack(false);
      toast({ tone: "success", title: "Sent back to the creator", body: r.title });
    },
  });
  const setStatus = useMutation({
    mutationFn: (to: NewStatus) => recruitingApi.setRequisitionStatus(reqId, to),
    onSuccess: (r) => {
      refresh();
      setConfirm(null);
      toast({ tone: "success", title: `Requisition is now ${REQUISITION_STATUS[r.status]?.label.toLowerCase() ?? r.status}` });
    },
    onError: failed("Could not change the status"),
  });
  const move = useMutation({
    mutationFn: (v: MoveRequest & { reason?: string }) => recruitingApi.moveStage(v.application.id, v.stage, v.reason),
    onSuccess: (a) => {
      refresh();
      setEnding(null);
      toast({ tone: "success", title: `Moved to ${a.stage}`, body: a.applicant_name });
    },
    onError: failed("Could not move the candidate"),
  });

  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const r = q.data.requisition;
  const actions = STATUS_ACTIONS[r.status] ?? [];
  const canSeePeople = q.data.columns.every((c) => c.applications.length === c.count);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={r.title}
        description={
          <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1">
            <Status map={REQUISITION_STATUS} value={r.status} />
            <span>{r.department_name}</span>
          </span>
        }
        actions={
          <>
            {r.can_edit && <Button variant="secondary" onClick={() => setEditing(true)}><Pencil aria-hidden className="size-4" />Edit</Button>}
            {r.can_submit && <Button loading={act.isPending && act.variables === "submit"} onClick={() => act.mutate("submit")}><Send aria-hidden className="size-4" />Send for approval</Button>}
            {r.can_approve && (
              <>
                <Button loading={act.isPending && act.variables === "approve"} onClick={() => act.mutate("approve")}><Check aria-hidden className="size-4" />Approve</Button>
                <Button variant="secondary" onClick={() => setSendingBack(true)}><X aria-hidden className="size-4" />Send back</Button>
              </>
            )}
            {r.can_add_application && <Button onClick={() => setAdding(true)}><UserPlus aria-hidden className="size-4" />Add a candidate</Button>}
            {r.can_change_status && actions.length > 0 && (
              <MenuRoot>
                <MenuTrigger asChild>
                  <Button variant="secondary">Change status<ChevronDown aria-hidden className="size-4" /></Button>
                </MenuTrigger>
                <MenuContent>
                  {actions.map((a, i) => (
                    <Fragment key={a.to}>
                      {a.destructive && i > 0 && !actions[i - 1]!.destructive && <MenuSeparator />}
                      <MenuItem danger={a.destructive} onSelect={() => (a.destructive ? setConfirm(a) : setStatus.mutate(a.to))}>{a.label}</MenuItem>
                    </Fragment>
                  ))}
                </MenuContent>
              </MenuRoot>
            )}
          </>
        }
      />

      {r.status === "draft" && r.rejection_reason && (
        <div role="status" className="enter rounded-md border border-line bg-warning-soft px-4 py-3 t-body text-warning">
          HR sent this back: {r.rejection_reason}
        </div>
      )}
      {r.status === "pending" && (
        <p role="status" className="enter t-body text-muted measure">
          Waiting for HR. {r.created_by_me ? "You cannot approve your own requisition." : "Someone other than the creator must approve it."}
        </p>
      )}

      <div className="enter"><Facts r={r} /></div>

      <section aria-label="Pipeline" className="flex flex-col gap-3">
        <h2 className="t-heading">Pipeline</h2>
        {r.status === "draft" || r.status === "pending" ? (
          <p className="t-body text-muted measure">Candidates can apply once HR approves the requisition.</p>
        ) : (
          <PipelineBoard
            columns={q.data.columns}
            hidePeople={!canSeePeople}
            busyId={move.isPending ? move.variables.application.id : null}
            onMove={(m) => (m.stage === "rejected" || m.stage === "withdrawn" ? setEnding(m) : move.mutate(m))}
          />
        )}
      </section>

      <Terms r={r} />

      <Dialog side open={editing} onOpenChange={setEditing} title="Edit requisition" description="Only a draft can be edited.">
        {editing && (
          <RequisitionForm
            initial={r}
            onCancel={() => setEditing(false)}
            onSaved={(saved, submitted) => {
              refresh();
              setEditing(false);
              toast({ tone: "success", title: submitted ? "Sent to HR for approval" : "Changes saved", body: saved.title });
            }}
          />
        )}
      </Dialog>

      {can("recruit:manage") && (
        <AddApplicationDialog
          key={adding ? "open" : "closed"}
          requisitionId={r.id}
          open={adding}
          onOpenChange={setAdding}
          onAdded={(appId) => {
            setAdding(false);
            toast({ tone: "success", title: "Candidate added" });
            navigate(`/recruiting/applications/${appId}`);
          }}
        />
      )}

      <ReasonDialog
        key={sendingBack ? "back-open" : "back-closed"}
        open={sendingBack}
        onOpenChange={setSendingBack}
        title="Send the requisition back"
        description="The creator sees your reason, can change the requisition and send it again."
        confirmLabel="Send back"
        busy={sendBack.isPending}
        error={sendBack.isError ? sendBack.error : null}
        onSubmit={(reason) => sendBack.mutate(reason)}
      />

      <ReasonDialog
        key={ending ? `end-${ending.application.id}-${ending.stage}` : "end-closed"}
        open={ending !== null}
        onOpenChange={(o) => !o && setEnding(null)}
        title={ending?.stage === "rejected" ? `Reject ${ending.application.applicant_name}` : `Mark ${ending?.application.applicant_name ?? "the candidate"} as withdrawn`}
        description="This ends the application. It cannot be undone. The reason stays in the history."
        confirmLabel={ending?.stage === "rejected" ? "Reject" : "Mark as withdrawn"}
        destructive={ending?.stage === "rejected"}
        busy={move.isPending}
        error={move.isError && ending ? move.error : null}
        onSubmit={(reason) => ending && move.mutate({ ...ending, reason })}
      />

      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={confirm?.label ?? ""}
        body="New candidates can no longer be added, and applications stay where they are. This cannot be undone."
        confirmLabel={confirm?.label ?? "Confirm"}
        destructive
        busy={setStatus.isPending}
        onConfirm={() => confirm && setStatus.mutate(confirm.to)}
      />
    </div>
  );
}
