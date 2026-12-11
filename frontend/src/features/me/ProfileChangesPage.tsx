import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Segmented, TextAreaField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { formatDateTime } from "@/features/requests/labels";
import { essApi, type EssProfileChangeQueueItem, type EssProfileChangeStatus } from "@/services/hr/ess";
import { CHANGE_STATUS } from "./ProfileChange";
import { errorText } from "./shared";

const FILTERS: { value: EssProfileChangeStatus; label: string }[] = [
  { value: "pending", label: "Waiting" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Not approved" },
];

/** Old and new value side by side, for the fields the request touches. */
function Proposal({ item }: { item: EssProfileChangeQueueItem }) {
  const c = item.change;
  const rows: { label: string; from: string; to: string }[] = [];
  if (c.first_name) rows.push({ label: "First name", from: item.current_first_name, to: c.first_name });
  if (c.last_name) rows.push({ label: "Last name", from: item.current_last_name, to: c.last_name });
  if (c.work_email) rows.push({ label: "Work email", from: item.current_work_email, to: c.work_email });
  return (
    <dl className="divide-y divide-line">
      {rows.map((r) => (
        <div key={r.label} className="grid grid-cols-[7rem_1fr] gap-3 py-2">
          <dt className="t-small text-muted">{r.label}</dt>
          <dd className="t-body min-w-0 break-words">
            <span className="text-muted">{r.from}</span>
            <span aria-hidden="true"> → </span>
            <span className="sr-only"> changes to </span>
            <span className="font-[560]">{r.to}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Status({ item }: { item: EssProfileChangeQueueItem }) {
  const s = CHANGE_STATUS[item.change.status] ?? { label: item.change.status, tone: "neutral" as Tone };
  return (
    <div className="flex flex-col items-start gap-1">
      <StatusPill tone={s.tone}>{s.label}</StatusPill>
      {item.change.note && <span className="t-small text-muted">{item.change.note}</span>}
    </div>
  );
}

function DecideDialog({ item, own, onClose }: { item: EssProfileChangeQueueItem; own: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string>();
  const name = `${item.current_first_name} ${item.current_last_name}`;
  const decide = useMutation({
    mutationFn: (d: "approve" | "reject") => essApi.decideProfileChange(item.change.id, d, note.trim()),
    onSuccess: (_r, d) => {
      void qc.invalidateQueries({ queryKey: ["hr", "profile-changes"] });
      toast({ tone: "success", title: d === "approve" ? "Change approved" : "Change not approved", body: name });
      onClose();
    },
    onError: (e) => {
      setError(errorText(e));
      void qc.invalidateQueries({ queryKey: ["hr", "profile-changes"] }); // already_decided: the queue has moved on
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Name or email change"
      description={`${name}, ${item.employee_number}`}
      footer={
        <>
          <Button variant="secondary" disabled={own} loading={decide.isPending && decide.variables === "reject"} onClick={() => { setError(undefined); decide.mutate("reject"); }}>
            Do not approve
          </Button>
          <Button disabled={own} loading={decide.isPending && decide.variables === "approve"} onClick={() => { setError(undefined); decide.mutate("approve"); }}>
            Approve
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-5">
        <Proposal item={item} />
        <p className="t-small text-muted">
          Approving updates the employee record and the sign-in together. A new email becomes the sign-in email at once and the person's open sessions end; the old email stops working.
        </p>
        {own && (
          <p className="enter rounded-md bg-sunken px-3 py-2.5 t-small text-muted">
            This is your own change, so someone else has to decide it.
          </p>
        )}
        <TextAreaField label="Note" hint="Optional. The employee sees it, and it is kept for audit." rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
        {error && <p role="alert" className="t-small text-danger">{error}</p>}
      </div>
    </Dialog>
  );
}

/** /hr/profile-changes: the queue of name and work email changes (FR-ESS-009). */
export function ProfileChangesPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState<EssProfileChangeStatus>("pending");
  const [open, setOpen] = useState<EssProfileChangeQueueItem | null>(null);
  const q = useQuery({ queryKey: ["hr", "profile-changes", status], queryFn: () => essApi.profileChangeQueue(status) });

  const columns: Column<EssProfileChangeQueueItem>[] = [
    {
      key: "employee",
      header: "Employee",
      cell: (r) => (
        <div className="min-w-0">
          <p className="truncate font-[560]">{r.current_first_name} {r.current_last_name}</p>
          <p className="truncate t-small text-muted">{r.employee_number}</p>
          {/* On a phone the status column is hidden, so the pill sits here and keeps its text. */}
          <div className="mt-1 sm:hidden">
            <Status item={r} />
          </div>
        </div>
      ),
    },
    {
      key: "asks",
      header: "Asks for",
      cell: (r) => (
        <div className="min-w-0 max-w-[9.5rem] break-all sm:max-w-none sm:break-words">
          {[r.change.first_name, r.change.last_name].filter(Boolean).length > 0 && (
            <p className="break-words">{[r.change.first_name ?? r.current_first_name, r.change.last_name ?? r.current_last_name].join(" ")}</p>
          )}
          {r.change.work_email && <p className="t-small text-muted">{r.change.work_email}</p>}
        </div>
      ),
    },
    { key: "requested", header: "Asked", cell: (r) => <span className="text-muted">{formatDateTime(r.change.requested_at)}</span>, hideOnMobile: true },
    { key: "status", header: "Status", cell: (r) => <Status item={r} />, hideOnMobile: true },
    {
      key: "action",
      header: "Action",
      cell: (r) =>
        r.change.status === "pending" ? (
          <Button size="sm" variant="secondary" aria-label={`Review name or email change for ${r.current_first_name} ${r.current_last_name}`} onClick={() => setOpen(r)}>
            Review
          </Button>
        ) : (
          <span className="t-small text-muted">{r.change.decided_at ? formatDateTime(r.change.decided_at) : ""}</span>
        ),
    },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Name and email changes"
        description="Employees ask to change their name or work email. Another person checks and approves each change."
      />
      <Segmented label="Status" value={status} onChange={setStatus} options={FILTERS} />
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <div className={q.data ? "enter" : undefined}>
          <DataTable
            caption="Name and email change requests"
            columns={columns}
            rows={q.data}
            rowKey={(r) => r.change.id}
            loading={q.isPending}
            emptyText={status === "pending" ? "Nothing is waiting for a decision." : `No ${status === "approved" ? "approved" : "declined"} changes.`}
          />
        </div>
      )}
      {open && <DecideDialog item={open} own={open.employee_id === user?.employee_id} onClose={() => setOpen(null)} />}
    </div>
  );
}
