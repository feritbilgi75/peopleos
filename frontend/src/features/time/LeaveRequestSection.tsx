import { useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { CalendarPlus } from "lucide-react";
import { ApiError } from "@/services/api";
import { timeApi, type LeaveRequest, type LeaveRequestInput } from "@/services/hr/time";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { newIdempotencyKey } from "@/lib/id";
import { STATE_TONE, formatDate } from "@/features/requests/labels";
import { FormMessage, errorText } from "./shared";
import { LEAVE_TYPE } from "./weeks";

// Leave requests use Module 1's own endpoints (/api/v1/hr/leave/requests, FR-TIME-009).
// Behind them, Module 4's workflow engine routes the approval and books the balance, so the
// same request also shows on the Module 4 request pages.
const FORM_FIELDS = ["leave_type", "start_date", "end_date"];
const isoToday = () => new Date().toISOString().slice(0, 10);

/** What a request's state means for the balance, in words. */
export function balanceNote(state: string): string {
  if (state === "approved" || state === "completed" || state === "in_progress") return "Booked: these days are already taken off your balance.";
  if (state === "rejected" || state === "cancelled") return "Nothing was taken off your balance.";
  return "Not booked yet. It counts against what you can still request until it is decided.";
}

/** "1 Dec – 2 Dec · 2 working days" */
export function leaveSpan(r: LeaveRequest): string {
  const days = Number(r.days);
  const range = r.start_date === r.end_date ? formatDate(r.start_date) : `${formatDate(r.start_date)} – ${formatDate(r.end_date)}`;
  return `${range} · ${days} working day${days === 1 ? "" : "s"}`;
}

export function LeaveStatus({ r }: { r: LeaveRequest }) {
  return <StatusPill tone={STATE_TONE[r.status] ?? "neutral"}>{r.status_label}</StatusPill>;
}

function RequestDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [type, setType] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<{ field?: string; message: string } | null>(null);
  // One key per attempt: a double click cannot create two requests. A refused attempt gets a new one.
  const idem = useRef(newIdempotencyKey());
  const send = useMutation({
    mutationFn: () =>
      timeApi.requestLeave(
        {
          leave_type: type as LeaveRequestInput["leave_type"],
          start_date: start,
          end_date: end || start,
          ...(note.trim() ? { note: note.trim() } : {}),
        },
        idem.current,
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["time", "leave-requests"] });
      void qc.invalidateQueries({ queryKey: ["requests"] });
      void qc.invalidateQueries({ queryKey: ["summary"] });
      toast({ tone: "success", title: "Request sent", body: "Your manager will decide." });
      idem.current = newIdempotencyKey();
      onOpenChange(false);
      setType("");
      setStart("");
      setEnd("");
      setNote("");
    },
    onError: (e) => {
      idem.current = newIdempotencyKey();
      setError(e instanceof ApiError ? { field: e.field, message: e.message } : { message: "The request could not be sent." });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    send.mutate();
  };
  const fieldError = (name: string) => (error?.field === name ? error.message : undefined);
  const general = error && !FORM_FIELDS.includes(error.field ?? "") ? error.message : null;
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Request leave"
      description="Your line manager decides. Approved days come off your balance."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="leave-form" loading={send.isPending} disabled={!type || !start}>Send request</Button>
        </>
      }
    >
      <form id="leave-form" onSubmit={submit} noValidate className="flex flex-col gap-4">
        <SelectField
          label="Type of leave"
          value={type}
          placeholder="Choose…"
          error={fieldError("leave_type")}
          onChange={(e) => setType(e.target.value)}
          options={Object.entries(LEAVE_TYPE).map(([value, label]) => ({ value, label }))}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="First day" type="date" value={start} min={isoToday()} error={fieldError("start_date")} onChange={(e) => setStart(e.target.value)} required />
          <TextField label="Last day (optional)" type="date" value={end} min={start || isoToday()} error={fieldError("end_date")} onChange={(e) => setEnd(e.target.value)} />
        </div>
        <TextAreaField label="Note for your manager (optional)" value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />
        {general && <FormMessage>{general}</FormMessage>}
      </form>
    </Dialog>
  );
}

function Row({ r, onCancel, cancelling }: { r: LeaveRequest; onCancel: (r: LeaveRequest) => void; cancelling: boolean }) {
  return (
    <li className="enter flex flex-wrap items-start justify-between gap-3 py-3">
      <div className="min-w-0">
        <Link to={`/requests/${r.id}`} className="t-body flex font-[560] hover:text-accent pointer-coarse:min-h-[44px] pointer-coarse:items-center">
          {LEAVE_TYPE[r.leave_type] ?? r.leave_type}
        </Link>
        <p className="t-small text-muted tabular">{leaveSpan(r)}</p>
        <p className="t-small text-muted">Sent {formatDate(r.created_at)}{r.waiting_on ? ` · with ${r.waiting_on}` : ""}</p>
        <p className="t-small text-muted">{balanceNote(r.status)}</p>
        {r.decision_note && <p className="t-small text-muted">Note: {r.decision_note}</p>}
      </div>
      <div className="flex items-center gap-2">
        <LeaveStatus r={r} />
        {r.can_cancel && (
          <Button variant="ghost" size="sm" loading={cancelling} aria-label={`Withdraw ${LEAVE_TYPE[r.leave_type] ?? r.leave_type} from ${formatDate(r.start_date)}`} onClick={() => onCancel(r)}>
            Withdraw
          </Button>
        )}
      </div>
    </li>
  );
}

/** Start a leave request from the leave screen and follow it until it is booked or turned down. */
export function LeaveRequestSection() {
  const qc = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const mine = useQuery({ queryKey: ["time", "leave-requests"], queryFn: timeApi.leaveRequests });
  const cancel = useMutation({
    mutationFn: (r: LeaveRequest) => timeApi.cancelLeave(r.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["time", "leave-requests"] });
      void qc.invalidateQueries({ queryKey: ["requests"] });
      toast({ tone: "success", title: "Request withdrawn", body: "Nothing was taken off your balance." });
    },
    onError: (e) => toast({ tone: "error", title: "Could not withdraw the request", body: errorText(e) }),
  });
  return (
    <Panel
      title="Leave requests"
      description="Your line manager decides. Once a request is approved, the days appear in what changed."
      actions={
        <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
          <CalendarPlus aria-hidden className="size-4" />
          Request leave
        </Button>
      }
    >
      {mine.isPending && <Skeleton className="h-10 w-full" />}
      {mine.isError && <ErrorState error={mine.error} onRetry={() => void mine.refetch()} />}
      {mine.data?.length === 0 && <EmptyState title="No leave requests yet">Ask for time off here. The request goes to your line manager.</EmptyState>}
      {mine.data && mine.data.length > 0 && (
        <ul className="divide-y divide-line" aria-label="Your leave requests">
          {mine.data.map((r) => (
            <Row key={r.id} r={r} onCancel={(x) => cancel.mutate(x)} cancelling={cancel.isPending && cancel.variables?.id === r.id} />
          ))}
        </ul>
      )}
      <RequestDialog open={open} onOpenChange={setOpen} />
    </Panel>
  );
}
