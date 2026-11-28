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
import { payrollApi, type BankChange, type BankChangeStatus } from "@/services/hr/payroll";
import { DataNotice, errorMessage } from "./shared";

const STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "Waiting for a decision", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Rejected", tone: "neutral" },
};

const FILTERS: { value: BankChangeStatus; label: string }[] = [
  { value: "pending", label: "Waiting" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
];

function DecideDialog({ change, own, onClose }: { change: BankChange; own: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string>();
  const decide = useMutation({
    mutationFn: (d: "approve" | "reject") => payrollApi.decideBankChange(change.id, d, note.trim()),
    onSuccess: (_r, d) => {
      qc.invalidateQueries({ queryKey: ["payroll", "bank-changes"] });
      toast({ tone: "success", title: d === "approve" ? "Bank change approved" : "Bank change rejected", body: change.employee_name });
      onClose();
    },
    onError: (e) => {
      setError(errorMessage(e, "The decision was not saved."));
      qc.invalidateQueries({ queryKey: ["payroll", "bank-changes"] }); // already_decided: the queue has moved on
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Bank change request"
      description={`${change.employee_name}, ${change.employee_number}`}
      footer={
        <>
          <Button variant="secondary" disabled={own} loading={decide.isPending && decide.variables === "reject"} onClick={() => { setError(undefined); decide.mutate("reject"); }}>
            Reject
          </Button>
          <Button disabled={own} loading={decide.isPending && decide.variables === "approve"} onClick={() => { setError(undefined); decide.mutate("approve"); }}>
            Approve
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-5">
        <dl className="divide-y divide-line">
          <div className="grid grid-cols-[8rem_1fr] gap-3 py-2">
            <dt className="t-small text-muted">New account</dt>
            <dd className="t-body tabular">{change.iban_masked}</dd>
          </div>
          <div className="grid grid-cols-[8rem_1fr] gap-3 py-2">
            <dt className="t-small text-muted">Account holder</dt>
            <dd className="t-body">{change.holder_name}</dd>
          </div>
          <div className="grid grid-cols-[8rem_1fr] gap-3 py-2">
            <dt className="t-small text-muted">Requested</dt>
            <dd className="t-body">{formatDateTime(change.requested_at)}</dd>
          </div>
        </dl>
        {own && (
          <p className="enter rounded-md bg-sunken px-3 py-2.5 t-small text-muted">
            This is your own bank change, so someone else has to decide it.
          </p>
        )}
        <TextAreaField label="Note" hint="Optional. Kept with the decision for audit." rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
        {error && <p role="alert" className="t-small text-danger">{error}</p>}
      </div>
    </Dialog>
  );
}

/** /hr/bank-changes: the queue of bank detail changes. Only the masked IBAN ever reaches this page. */
export function BankChangesPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState<BankChangeStatus>("pending");
  const [open, setOpen] = useState<BankChange | null>(null);
  const q = useQuery({ queryKey: ["payroll", "bank-changes", status], queryFn: () => payrollApi.bankChanges(status) });

  const columns: Column<BankChange>[] = [
    {
      key: "employee",
      header: "Employee",
      cell: (c) => (
        <div className="min-w-0">
          <p className="truncate font-[560]">{c.employee_name}</p>
          <p className="truncate t-small text-muted">{c.employee_number}</p>
        </div>
      ),
    },
    { key: "iban", header: "New account", cell: (c) => <span className="tabular">{c.iban_masked}</span> },
    { key: "holder", header: "Account holder", cell: (c) => c.holder_name, hideOnMobile: true },
    { key: "requested", header: "Requested", cell: (c) => <span className="text-muted">{formatDateTime(c.requested_at)}</span>, hideOnMobile: true },
    {
      key: "status",
      header: "Status",
      cell: (c) => {
        const s = STATUS[c.status] ?? { label: c.status, tone: "neutral" as Tone };
        return (
          <div className="flex flex-col items-start gap-1">
            <StatusPill tone={s.tone}>{s.label}</StatusPill>
            {c.note && <span className="t-small text-muted">{c.note}</span>}
          </div>
        );
      },
    },
    {
      key: "action",
      header: "Action",
      cell: (c) =>
        c.status === "pending" ? (
          <Button size="sm" variant="secondary" aria-label={`Review bank change for ${c.employee_name}`} onClick={() => setOpen(c)}>
            Review
          </Button>
        ) : (
          <span className="t-small text-muted">{c.decided_at ? formatDateTime(c.decided_at) : ""}</span>
        ),
    },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Bank change requests"
        description="Employees ask to change the account their pay goes to. Another person checks and approves each change."
      />
      <Segmented label="Status" value={status} onChange={setStatus} options={FILTERS} />
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <div className={q.data ? "enter" : undefined}>
          <DataTable
            caption="Bank change requests"
            columns={columns}
            rows={q.data}
            rowKey={(c) => c.id}
            loading={q.isPending}
            emptyText={status === "pending" ? "Nothing is waiting for a decision." : `No ${status} bank changes.`}
          />
        </div>
      )}
      <DataNotice />
      {open && <DecideDialog change={open} own={open.employee_id === user?.employee_id} onClose={() => setOpen(null)} />}
    </div>
  );
}
