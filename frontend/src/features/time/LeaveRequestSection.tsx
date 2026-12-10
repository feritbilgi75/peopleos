import { useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { CalendarPlus } from "lucide-react";
import { api, ApiError, type Definition, type Instance } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { newIdempotencyKey } from "@/lib/id";
import { STATE_LABEL, STATE_TONE, formatDate } from "@/features/requests/labels";
import { FormMessage } from "./shared";
import { LEAVE_TYPE } from "./weeks";

// Leave requests and their approval belong to Module 4 (FR-TIME-009). This screen only
// starts one through that module's own endpoints and shows where it stands. The approval
// rule and the balance booking are not repeated here.
const KNOWN_FIELDS = new Set(["leave_type", "start_date", "end_date", "reason"]);
const FORM_FIELDS = ["leave_type", "start_date", "end_date"];
const isoToday = () => new Date().toISOString().slice(0, 10);

/** What a request's state means for the balance, in words. */
function balanceNote(state: string): string {
  if (state === "approved" || state === "completed") return "Booked: these days are already taken off your balance.";
  if (state === "rejected" || state === "cancelled") return "Nothing was taken off your balance.";
  return "Not booked yet. It counts against what you can still request until it is decided.";
}

function RequestDialog({ def, open, onOpenChange }: { def: Definition; open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const types = def.fields.find((f) => f.name === "leave_type")?.options ?? [];
  const [type, setType] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<{ field?: string; message: string } | null>(null);
  // One key per attempt: a double click cannot create two requests. A refused attempt gets a new one.
  const idem = useRef(newIdempotencyKey());
  const send = useMutation({
    mutationFn: () =>
      api.submitRequest(
        def.key,
        { leave_type: type, start_date: start, end_date: end || start, ...(note.trim() ? { reason: note.trim() } : {}) },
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
          options={types.map((t) => ({ value: t, label: LEAVE_TYPE[t] ?? t }))}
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

function Row({ r }: { r: Instance }) {
  return (
    <li className="enter flex flex-wrap items-start justify-between gap-3 py-3">
      <div className="min-w-0">
        <Link to={`/requests/${r.id}`} className="t-body flex font-[560] hover:text-accent pointer-coarse:min-h-[44px] pointer-coarse:items-center">{r.title}</Link>
        <p className="t-small text-muted">Sent {formatDate(r.created_at)}{r.current_task ? ` · with ${r.current_task}` : ""}</p>
        <p className="t-small text-muted">{balanceNote(r.state)}</p>
      </div>
      <StatusPill tone={STATE_TONE[r.state] ?? "neutral"}>{STATE_LABEL[r.state] ?? r.state}</StatusPill>
    </li>
  );
}

/** Start a leave request from the leave screen and follow it until it is booked or turned down. */
export function LeaveRequestSection() {
  const [open, setOpen] = useState(false);
  const defs = useQuery({ queryKey: ["definitions"], queryFn: api.definitions });
  const mine = useQuery({
    queryKey: ["time", "leave-requests"],
    queryFn: () => api.myRequests(),
    select: (all) => all.filter((r) => r.category === "leave"),
  });
  const def = defs.data?.find((d) => d.category === "leave");
  const needsFullForm = def?.fields.some((f) => f.required && !KNOWN_FIELDS.has(f.name)) ?? false;
  return (
    <Panel
      title="Leave requests"
      description="Your line manager decides. Once a request is approved, the days appear in what changed."
      actions={
        def &&
        (needsFullForm ? (
          <Link to={`/requests/new/${def.key}`} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong bg-surface px-3 t-small font-[550] hover:bg-sunken">
            <CalendarPlus aria-hidden className="size-4" />
            Request leave
          </Link>
        ) : (
          <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
            <CalendarPlus aria-hidden className="size-4" />
            Request leave
          </Button>
        ))
      }
    >
      {mine.isPending && <Skeleton className="h-10 w-full" />}
      {mine.isError && <ErrorState error={mine.error} onRetry={() => void mine.refetch()} />}
      {defs.isSuccess && !def && <p className="t-small text-muted">Leave requests are not set up yet. Ask the People team.</p>}
      {mine.data?.length === 0 && <EmptyState title="No leave requests yet">Ask for time off here. The request goes to your line manager.</EmptyState>}
      {mine.data && mine.data.length > 0 && (
        <ul className="divide-y divide-line" aria-label="Your leave requests">
          {mine.data.map((r) => <Row key={r.id} r={r} />)}
        </ul>
      )}
      {def && !needsFullForm && <RequestDialog def={def} open={open} onOpenChange={setOpen} />}
    </Panel>
  );
}
