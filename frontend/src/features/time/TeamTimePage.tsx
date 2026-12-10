import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Eye, X } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";
import { timeApi, type Decision, type FlexArrangement, type LeaveRequest, type TeamRow } from "@/services/hr/time";
import { describeFlex } from "./FlexSection";
import { LeaveStatus, leaveSpan } from "./LeaveRequestSection";
import { FormMessage, Status, errorText } from "./shared";
import { WeekDays } from "./WeekDays";
import { WeekNav } from "./WeekNav";
import { FLEX_KIND, FLEX_STATUS, LEAVE_TYPE, TIMESHEET_STATUS, currentWeekKey, formatMinutes } from "./weeks";

/** Asks for a note, then sends the decision. The note is required to send a timesheet back. */
function NoteDialog({
  title,
  description,
  confirmLabel,
  required,
  open,
  onOpenChange,
  onSubmit,
  busy,
  error,
}: {
  title: string;
  description: string;
  confirmLabel: string;
  required: boolean;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onSubmit: (note: string) => void;
  busy: boolean;
  error: unknown;
}) {
  const [note, setNote] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit(note.trim());
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="note-form" variant="danger" loading={busy} disabled={required && note.trim().length < 3}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <form id="note-form" onSubmit={submit} className="flex flex-col gap-4">
        <TextAreaField label={required ? "Reason" : "Note (optional)"} value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} rows={3} />
        {error !== null && error !== undefined && <FormMessage>{errorText(error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

function WeekDetail({ row, week, onClose }: { row: TeamRow | null; week: string; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["time", "week", row?.employee_id, week],
    queryFn: () => timeApi.week(row?.employee_id as number, week),
    enabled: row !== null,
  });
  return (
    <Dialog
      side
      open={row !== null}
      onOpenChange={(o) => !o && onClose()}
      title={row ? row.employee_name : "Week"}
      description={row ? `${row.job_title}. Hours for ${week}.` : undefined}
    >
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && (
        <div className="enter flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Status map={TIMESHEET_STATUS} value={q.data.status} />
            <p className="t-small text-muted tabular">
              {formatMinutes(q.data.total_minutes)} worked, overtime {formatMinutes(q.data.overtime_minutes)}
            </p>
          </div>
          <WeekDays days={q.data.days} today="" />
          {q.data.total_minutes > 0 && q.data.days.every((d) => d.entries.length === 0) && (
            <p className="t-small text-muted">These hours were imported as a weekly total, so there are no single entries.</p>
          )}
        </div>
      )}
    </Dialog>
  );
}

function TimesheetsPanel({ week, departmentId }: { week: string; departmentId: number | undefined }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [viewing, setViewing] = useState<TeamRow | null>(null);
  const [rejecting, setRejecting] = useState<TeamRow | null>(null);
  const q = useQuery({
    queryKey: ["time", "team", week, departmentId ?? null],
    queryFn: () => timeApi.team({ week, department_id: departmentId }),
  });
  const decide = useMutation({
    mutationFn: (v: { row: TeamRow; decision: Decision; note?: string }) =>
      timeApi.decide(v.row.timesheet_id as number, v.decision, v.note),
    onSuccess: (_d, v) => {
      void qc.invalidateQueries({ queryKey: ["time"] });
      toast({ tone: "success", title: v.decision === "approve" ? "Week approved" : "Week sent back", body: v.row.employee_name });
      setRejecting(null);
    },
    onError: (e) => toast({ tone: "error", title: "Could not save the decision", body: errorText(e) }),
  });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const rows = q.data?.rows;
  return (
    <>
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {rows?.length === 0 && <EmptyState title="No one to show">No one reports to you for this view.</EmptyState>}
      {rows && rows.length > 0 && (
        <ul className="enter divide-y divide-line rounded-md border border-line bg-surface" aria-label="Timesheets of your team for the week">
          {rows.map((r) => (
            <li key={r.employee_id} className="grid gap-x-4 gap-y-2 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-center">
              <div className="min-w-0">
                <p className="t-body font-[560]">{r.employee_name}</p>
                <p className="t-small text-muted">{r.job_title}</p>
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <p className="t-body tabular">
                  {r.total_minutes ? formatMinutes(r.total_minutes) : "No hours"}
                  {r.overtime_minutes > 0 && <span className="text-warning"> · overtime {formatMinutes(r.overtime_minutes)}</span>}
                </p>
                <Status map={TIMESHEET_STATUS} value={r.status} />
              </div>
              <div className="flex flex-wrap gap-1.5 sm:justify-end">
                {r.timesheet_id !== null && (
                  <Button variant="ghost" size="sm" aria-label={`View hours of ${r.employee_name}`} onClick={() => setViewing(r)}>
                    <Eye aria-hidden className="size-4" />
                    View
                  </Button>
                )}
                {r.can_decide && (
                  <>
                    <Button size="sm" aria-label={`Approve ${r.employee_name}`} loading={decide.isPending && decide.variables?.row === r && decide.variables.decision === "approve"} onClick={() => decide.mutate({ row: r, decision: "approve" })}>
                      <Check aria-hidden className="size-4" />
                      Approve
                    </Button>
                    <Button variant="secondary" size="sm" aria-label={`Send back ${r.employee_name}`} onClick={() => setRejecting(r)}>
                      <X aria-hidden className="size-4" />
                      Send back
                    </Button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <WeekDetail row={viewing} week={week} onClose={() => setViewing(null)} />
      <NoteDialog
        key={rejecting?.employee_id ?? "none"}
        title={rejecting ? `Send ${rejecting.employee_name}'s week back` : "Send back"}
        description="They can fix the hours and send the week again."
        confirmLabel="Send back"
        required
        open={rejecting !== null}
        onOpenChange={(o) => !o && setRejecting(null)}
        busy={decide.isPending}
        error={decide.isError && rejecting ? decide.error : null}
        onSubmit={(note) => rejecting && decide.mutate({ row: rejecting, decision: "reject", note })}
      />
    </>
  );
}

function FlexRequests() {
  const qc = useQueryClient();
  const toast = useToast();
  const [declining, setDeclining] = useState<FlexArrangement | null>(null);
  const q = useQuery({ queryKey: ["time", "flex", "team"], queryFn: () => timeApi.flex({ scope: "team", status: "requested" }) });
  const decide = useMutation({
    mutationFn: (v: { flex: FlexArrangement; decision: Decision; note?: string }) => timeApi.decideFlex(v.flex.id, v.decision, v.note),
    onSuccess: (_d, v) => {
      void qc.invalidateQueries({ queryKey: ["time"] });
      toast({ tone: "success", title: v.decision === "approve" ? "Arrangement approved" : "Arrangement declined", body: v.flex.employee_name });
      setDeclining(null);
    },
    onError: (e) => toast({ tone: "error", title: "Could not save the decision", body: errorText(e) }),
  });
  return (
    <Panel title="Flexible work requests" description="Requests that wait for your decision.">
      {q.isPending && <Skeleton className="h-12 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data?.length === 0 && <EmptyState title="Nothing to decide">New requests from your team appear here.</EmptyState>}
      {q.data && q.data.length > 0 && (
        <ul className="divide-y divide-line">
          {q.data.map((f) => (
            <li key={f.id} className="enter flex flex-wrap items-start justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="t-body font-[560]">{f.employee_name} · {FLEX_KIND[f.kind] ?? f.kind}</p>
                <p className="t-small text-muted">{describeFlex(f)}</p>
              </div>
              <div className="flex items-center gap-2">
                <Status map={FLEX_STATUS} value={f.status} />
                {f.can_decide && (
                  <>
                    <Button size="sm" aria-label={`Approve ${f.employee_name}'s request`} onClick={() => decide.mutate({ flex: f, decision: "approve" })}>Approve</Button>
                    <Button variant="secondary" size="sm" aria-label={`Decline ${f.employee_name}'s request`} onClick={() => setDeclining(f)}>Decline</Button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <NoteDialog
        key={declining?.id ?? "none"}
        title={declining ? `Decline ${declining.employee_name}'s request` : "Decline"}
        description="Add a note so they know why."
        confirmLabel="Decline"
        required={false}
        open={declining !== null}
        onOpenChange={(o) => !o && setDeclining(null)}
        busy={decide.isPending}
        error={decide.isError && declining ? decide.error : null}
        onSubmit={(note) => declining && decide.mutate({ flex: declining, decision: "reject", note })}
      />
    </Panel>
  );
}

/** Leave requests waiting for a decision (FR-TIME-009): the team's, or everyone's for HR. */
function LeaveApprovals() {
  const qc = useQueryClient();
  const toast = useToast();
  const [declining, setDeclining] = useState<LeaveRequest | null>(null);
  const q = useQuery({ queryKey: ["time", "leave-approvals"], queryFn: timeApi.leaveApprovals });
  const decide = useMutation({
    mutationFn: (v: { req: LeaveRequest; decision: Decision; note?: string }) => timeApi.decideLeave(v.req.id, v.decision, v.note),
    onSuccess: (_d, v) => {
      void qc.invalidateQueries({ queryKey: ["time"] });
      void qc.invalidateQueries({ queryKey: ["requests"] });
      void qc.invalidateQueries({ queryKey: ["summary"] });
      toast({ tone: "success", title: v.decision === "approve" ? "Leave approved" : "Leave not approved", body: v.req.employee_name });
      setDeclining(null);
    },
    onError: (e) => toast({ tone: "error", title: "Could not save the decision", body: errorText(e) }),
  });
  return (
    <Panel title="Leave approvals" description="Leave requests that wait for a decision. Approved days come off the person's balance.">
      {q.isPending && <Skeleton className="h-12 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data?.length === 0 && <EmptyState title="No leave to decide">New leave requests from your team appear here.</EmptyState>}
      {q.data && q.data.length > 0 && (
        <ul className="divide-y divide-line" aria-label="Leave requests waiting for a decision">
          {q.data.map((r) => (
            <li key={r.id} className="enter flex flex-wrap items-start justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="t-body font-[560]">{r.employee_name} · {LEAVE_TYPE[r.leave_type] ?? r.leave_type}</p>
                <p className="t-small text-muted tabular">{leaveSpan(r)}</p>
                {r.note && <p className="t-small text-muted">“{r.note}”</p>}
                {!r.can_decide && r.waiting_on && <p className="t-small text-muted">With {r.waiting_on}</p>}
              </div>
              <div className="flex items-center gap-2">
                <LeaveStatus r={r} />
                {r.can_decide && (
                  <>
                    <Button size="sm" aria-label={`Approve ${r.employee_name}'s leave`} loading={decide.isPending && decide.variables?.req.id === r.id && decide.variables.decision === "approve"} onClick={() => decide.mutate({ req: r, decision: "approve" })}>
                      <Check aria-hidden className="size-4" />
                      Approve
                    </Button>
                    <Button variant="secondary" size="sm" aria-label={`Reject ${r.employee_name}'s leave`} onClick={() => setDeclining(r)}>
                      <X aria-hidden className="size-4" />
                      Reject
                    </Button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <NoteDialog
        key={declining?.id ?? "none"}
        title={declining ? `Reject ${declining.employee_name}'s leave` : "Reject"}
        description="Say why, so they can plan again. Nothing is taken off their balance."
        confirmLabel="Reject"
        required
        open={declining !== null}
        onOpenChange={(o) => !o && setDeclining(null)}
        busy={decide.isPending}
        error={decide.isError && declining ? decide.error : null}
        onSubmit={(note) => declining && decide.mutate({ req: declining, decision: "reject", note })}
      />
    </Panel>
  );
}

export function TeamTimePage() {
  const { can } = useAuth();
  const isHr = can("time:manage");
  const [week, setWeek] = useState(currentWeekKey);
  const [department, setDepartment] = useState("");
  const departments = useQuery({ queryKey: ["departments"], queryFn: api.departments, enabled: isHr });
  const departmentId = department ? Number(department) : undefined;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Team time"
        description="Approve your team's weekly hours, leave and flexible work. You cannot decide your own."
        actions={<WeekNav week={week} onChange={setWeek} />}
      />
      {isHr && (
        <SelectField
          label="Department"
          className="max-w-72"
          value={department}
          onChange={(e) => setDepartment(e.target.value)}
          placeholder="Choose a department"
          options={(departments.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))}
        />
      )}
      {isHr && !department ? (
        <EmptyState title="Choose a department">HR sees one department at a time.</EmptyState>
      ) : (
        <TimesheetsPanel week={week} departmentId={departmentId} />
      )}
      <LeaveApprovals />
      <FlexRequests />
    </div>
  );
}
