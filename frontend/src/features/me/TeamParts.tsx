import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { timeApi } from "@/services/hr/time";
import type { EssPendingFlex, EssPendingTimesheet, EssTeamEvent, EssTeamMember } from "@/services/hr/ess";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { TextAreaField } from "@/components/ui/Fields";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { FLEX_KIND, FormMessage, TOUCH, WEEKDAY, WeekStatus, dayShort, days, errorText, hoursLabel, stagger } from "./shared";

type Target =
  | { kind: "timesheet"; id: number; name: string; what: string }
  | { kind: "flex"; id: number; name: string; what: string };

/** Approve at once. A rejection asks for a note, because the person needs to know why. */
function useDecision() {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: ({ target, decision, note }: { target: Target; decision: "approve" | "reject"; note?: string }): Promise<unknown> =>
      target.kind === "timesheet" ? timeApi.decide(target.id, decision, note) : timeApi.decideFlex(target.id, decision, note),
    onSuccess: async (_d, v) => {
      toast({ tone: "success", title: v.decision === "approve" ? "Approved" : "Sent back", body: `${v.target.name}: ${v.target.what}` });
      await qc.invalidateQueries({ queryKey: ["ess", "team"] });
    },
    onError: (e) => toast({ tone: "error", title: "Not saved", body: errorText(e) }),
  });
}

function RejectDialog({ target, busy, error, onSubmit, onClose }: { target: Target; busy: boolean; error: string | null; onSubmit: (note: string) => void; onClose: () => void }) {
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && !busy && onClose()}
      title={target.kind === "timesheet" ? "Send hours back" : "Decline request"}
      description={`${target.name}: ${target.what}`}
      footer={
        <>
          <Button variant="secondary" className="min-h-[44px] sm:min-h-9" onClick={onClose}>Cancel</Button>
          <Button
            variant="danger"
            loading={busy}
            className="min-h-[44px] sm:min-h-9"
            onClick={() => {
              if (note.trim().length < 3) return setProblem("Say why, in at least three characters.");
              setProblem(null);
              onSubmit(note.trim());
            }}
          >
            {target.kind === "timesheet" ? "Send back" : "Decline"}
          </Button>
        </>
      }
    >
      <div className={`flex flex-col gap-3 ${TOUCH}`}>
        <TextAreaField label="Note for the employee" value={note} onChange={(e) => setNote(e.target.value)} rows={3} error={problem ?? undefined} maxLength={500} />
        {error && <FormMessage>{error}</FormMessage>}
      </div>
    </Dialog>
  );
}

function Row({ i, children }: { i: number; children: React.ReactNode }) {
  return (
    <li className="enter flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between" style={stagger(i)}>
      {children}
    </li>
  );
}

export function PendingDecisions({ sheets, flex }: { sheets: EssPendingTimesheet[]; flex: EssPendingFlex[] }) {
  const decide = useDecision();
  const [rejecting, setRejecting] = useState<Target | null>(null);
  const [rejectError, setRejectError] = useState<string | null>(null);
  const approve = (target: Target) => decide.mutate({ target, decision: "approve" });
  const reject = (note: string) => {
    if (!rejecting) return;
    setRejectError(null);
    decide.mutate(
      { target: rejecting, decision: "reject", note },
      { onSuccess: () => setRejecting(null), onError: (e) => setRejectError(errorText(e)) },
    );
  };
  return (
    <>
      <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
        {sheets.map((s, i) => {
          const target: Target = { kind: "timesheet", id: s.timesheet_id, name: s.employee_name, what: `hours for ${s.week}` };
          return (
            <Row key={`ts-${s.timesheet_id}`} i={i}>
              <div className="min-w-0">
                <p className="t-body font-[560]">{s.employee_name}</p>
                <p className="t-small text-muted tabular">
                  Hours for {s.week}: {hoursLabel(s.total_minutes)}
                  {s.overtime_minutes > 0 ? `, overtime ${hoursLabel(s.overtime_minutes)}` : ""}
                </p>
              </div>
              <div className="flex gap-2 max-sm:flex-col">
                <Button size="sm" aria-label={`Approve hours of ${s.employee_name}`} className="min-h-[44px] sm:min-h-8" onClick={() => approve(target)} disabled={decide.isPending}>
                  <Check aria-hidden className="size-4" /> Approve
                </Button>
                <Button variant="secondary" size="sm" aria-label={`Send back hours of ${s.employee_name}`} className="min-h-[44px] sm:min-h-8" onClick={() => { setRejectError(null); setRejecting(target); }}>
                  <X aria-hidden className="size-4" /> Send back
                </Button>
              </div>
            </Row>
          );
        })}
        {flex.map((f, i) => {
          const what = `${FLEX_KIND[f.kind] ?? f.kind}${f.weekdays.length ? ` on ${f.weekdays.map((d) => WEEKDAY[d] ?? d).join(", ")}` : ""}`;
          const target: Target = { kind: "flex", id: f.id, name: f.employee_name, what };
          return (
            <Row key={`fx-${f.id}`} i={sheets.length + i}>
              <div className="min-w-0">
                <p className="t-body font-[560]">{f.employee_name}</p>
                <p className="t-small text-muted">
                  Flexible work: {what}, from {dayShort(f.start_date)}{f.end_date ? ` to ${dayShort(f.end_date)}` : ""}
                </p>
              </div>
              <div className="flex gap-2 max-sm:flex-col">
                <Button size="sm" aria-label={`Approve flexible work of ${f.employee_name}`} className="min-h-[44px] sm:min-h-8" onClick={() => approve(target)} disabled={decide.isPending}>
                  <Check aria-hidden className="size-4" /> Approve
                </Button>
                <Button variant="secondary" size="sm" aria-label={`Decline flexible work of ${f.employee_name}`} className="min-h-[44px] sm:min-h-8" onClick={() => { setRejectError(null); setRejecting(target); }}>
                  <X aria-hidden className="size-4" /> Decline
                </Button>
              </div>
            </Row>
          );
        })}
      </ul>
      {rejecting && <RejectDialog target={rejecting} busy={decide.isPending} error={rejectError} onSubmit={reject} onClose={() => setRejecting(null)} />}
    </>
  );
}

const EVENT: Record<string, { label: string; tone: Tone }> = {
  absent: { label: "Absent", tone: "neutral" },
  leave: { label: "On leave", tone: "info" },
  remote_days: { label: "Remote days", tone: "info" },
  compressed_week: { label: "Compressed week", tone: "info" },
  reduced_hours: { label: "Reduced hours", tone: "info" },
};

export function TeamCalendar({ events, from, to }: { events: EssTeamEvent[]; from: string; to: string }) {
  if (events.length === 0) return <p className="t-body text-muted">No one is away or on a flexible arrangement between {dayShort(from)} and {dayShort(to)}.</p>;
  return (
    <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
      {events.map((e, i) => {
        const meta = EVENT[e.kind] ?? { label: e.kind, tone: "neutral" as Tone };
        const span = e.end_date === e.start_date ? dayShort(e.start_date) : e.end_date ? `${dayShort(e.start_date)} – ${dayShort(e.end_date)}` : `from ${dayShort(e.start_date)}, no end date`;
        return (
          <Row key={`${e.employee_id}-${e.kind}-${e.start_date}-${i}`} i={i}>
            <div className="min-w-0">
              <p className="t-body font-[560]">{e.employee_name}</p>
              <p className="t-small text-muted tabular">{span}{e.days ? `, ${days(e.days)} day${Number(e.days) === 1 ? "" : "s"}` : ""}</p>
            </div>
            <StatusPill tone={meta.tone}>{meta.label}</StatusPill>
          </Row>
        );
      })}
    </ul>
  );
}

export function TeamList({ members }: { members: EssTeamMember[] }) {
  return (
    <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
      {members.map((m, i) => (
        <li key={m.id} className="enter grid gap-x-6 gap-y-2 px-4 py-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,1.4fr)_minmax(0,1.6fr)] lg:items-center" style={stagger(i)}>
          <div className="min-w-0">
            <p className="t-body font-[560]">{m.first_name} {m.last_name}</p>
            <p className="t-small text-muted">{m.job_title}, {m.location}</p>
            <a href={`mailto:${m.work_email}`} className="inline-flex min-h-[44px] items-center t-small text-accent hover:underline sm:min-h-6">{m.work_email}</a>
          </div>
          <p className="t-small text-muted tabular">
            {m.annual_remaining_days !== null && m.annual_entitled_days !== null
              ? `${days(m.annual_remaining_days)} of ${days(m.annual_entitled_days)} annual days left`
              : "No annual leave balance"}
            {!m.direct && <span className="block">Reports through another manager</span>}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <WeekStatus status={m.week_status} />
            <span className="t-small text-muted tabular">{hoursLabel(m.week_total_minutes)} this week</span>
            {m.pending_flex > 0 && <StatusPill tone="warning">Flexible work request</StatusPill>}
          </div>
        </li>
      ))}
    </ul>
  );
}
