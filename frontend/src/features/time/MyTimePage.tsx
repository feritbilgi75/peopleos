import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogIn, LogOut, Send } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { timeApi, type TimesheetWeek } from "@/services/hr/time";
import { MyFlexPanel } from "./FlexSection";
import { FormMessage, Status, errorText, useNow } from "./shared";
import { WeekDays } from "./WeekDays";
import { WeekNav } from "./WeekNav";
import { TIMESHEET_STATUS, clockTime, currentWeekKey, formatMinutes } from "./weeks";

const todayIso = () => new Date().toISOString().slice(0, 10);

/** Hours against the 45-hour week: a plain bar, with the overtime part marked. */
function WeekTotals({ week }: { week: TimesheetWeek }) {
  const limit = week.weekly_limit_minutes;
  const within = Math.min(week.total_minutes, limit);
  const share = (m: number) => `${Math.min(100, (m / Math.max(limit, week.total_minutes, 1)) * 100)}%`;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
        <p className="t-body">
          <span className="font-[560] tabular">{formatMinutes(week.total_minutes)}</span>
          <span className="text-muted"> of {formatMinutes(limit)} before overtime</span>
        </p>
        <p className={week.overtime_minutes > 0 ? "t-body font-[560] text-warning" : "t-body text-muted"}>
          Overtime <span className="tabular">{formatMinutes(week.overtime_minutes)}</span>
        </p>
      </div>
      <div
        role="img"
        aria-label={`${formatMinutes(week.total_minutes)} worked, ${formatMinutes(week.overtime_minutes)} of it overtime`}
        className="flex h-1.5 overflow-hidden rounded-sm bg-sunken"
      >
        <div className="bg-neutral" style={{ width: share(within) }} />
        <div className="bg-warning" style={{ width: share(week.overtime_minutes) }} />
      </div>
    </div>
  );
}

function AddHoursDialog({ day, onClose }: { day: string | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("17:00");
  const add = useMutation({
    mutationFn: () => timeApi.addEntry({ work_date: day as string, start, end }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["time"] });
      toast({ tone: "success", title: "Hours added" });
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    add.mutate();
  };
  return (
    <Dialog
      open={day !== null}
      onOpenChange={(o) => !o && onClose()}
      title="Add hours"
      description={day ? `For ${day}. A 30-minute break is taken off spans over 6 hours.` : undefined}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="hours-form" loading={add.isPending}>Add hours</Button>
        </>
      }
    >
      <form id="hours-form" onSubmit={submit} className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="From" type="time" value={start} onChange={(e) => setStart(e.target.value)} required />
          <TextField label="To" type="time" value={end} onChange={(e) => setEnd(e.target.value)} required />
        </div>
        {add.isError && <FormMessage>{errorText(add.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

function ClockPanel({ week }: { week: TimesheetWeek }) {
  const qc = useQueryClient();
  const toast = useToast();
  const now = useNow();
  const open = week.open_entry;
  const refresh = () => qc.invalidateQueries({ queryKey: ["time"] });
  const toggle = useMutation({
    mutationFn: () => (open ? timeApi.clockOut() : timeApi.clockIn()),
    onSuccess: () => {
      void refresh();
      toast({ tone: "success", title: open ? "Clocked out" : "Clocked in" });
    },
    onError: (e) => toast({ tone: "error", title: "Could not update the clock", body: errorText(e) }),
  });
  const running = open?.clock_in ? Math.max(0, Math.floor((now - new Date(open.clock_in).getTime()) / 60_000)) : 0;
  return (
    <Panel title="Clock" description="Times use the server clock (UTC).">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          {open?.clock_in ? (
            <>
              <p className="t-heading">Clocked in since {clockTime(open.clock_in)}</p>
              <p className="t-small text-muted tabular">{formatMinutes(running)} so far</p>
            </>
          ) : (
            <>
              <p className="t-heading">Not clocked in</p>
              <p className="t-small text-muted">Clock in when you start, or add the hours of a day below.</p>
            </>
          )}
        </div>
        <Button size="md" variant={open ? "secondary" : "primary"} loading={toggle.isPending} onClick={() => toggle.mutate()}>
          {open ? <LogOut aria-hidden className="size-4" /> : <LogIn aria-hidden className="size-4" />}
          {open ? "Clock out" : "Clock in"}
        </Button>
      </div>
    </Panel>
  );
}

export function MyTimePage() {
  const { user } = useAuth();
  const employeeId = user?.employee_id ?? null;
  const qc = useQueryClient();
  const toast = useToast();
  const [week, setWeek] = useState(currentWeekKey);
  const [addFor, setAddFor] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["time", "week", employeeId, week],
    queryFn: () => timeApi.week(employeeId as number, week),
    enabled: employeeId !== null,
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["time"] });
  const remove = useMutation({
    mutationFn: (id: number) => timeApi.deleteEntry(id),
    onSuccess: () => void refresh(),
    onError: (e) => toast({ tone: "error", title: "Could not remove the hours", body: errorText(e) }),
  });
  const submit = useMutation({
    mutationFn: (id: number) => timeApi.submit(id),
    onSuccess: () => {
      void refresh();
      toast({ tone: "success", title: "Week sent", body: "Your manager will approve or send it back." });
    },
    onError: (e) => toast({ tone: "error", title: "Could not send the week", body: errorText(e) }),
  });
  const w = q.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="My time"
        description="Record your hours, then send the week to your manager."
        actions={<WeekNav week={week} onChange={setWeek} />}
      />
      {employeeId === null && <ErrorState error={new Error("No employee record")} />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && employeeId !== null && (
        <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading your week">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      )}
      {w && employeeId !== null && (
        <>
          <div className="enter"><ClockPanel week={w} /></div>
          <div className="enter">
            <Panel
              title="This week"
              description="Hours by day"
              actions={<Status map={TIMESHEET_STATUS} value={w.status} />}
            >
              {w.status === "rejected" && w.decision_note && (
                <p role="status" className="enter mb-4 rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">
                  Your manager sent this week back: {w.decision_note}
                </p>
              )}
              <WeekDays
                days={w.days}
                today={todayIso()}
                onAdd={w.can_edit ? setAddFor : undefined}
                onDelete={w.can_edit ? (id) => remove.mutate(id) : undefined}
              />
              <div className="mt-4 flex flex-col gap-4 border-t border-line pt-4 sm:flex-row sm:items-end sm:justify-between">
                <div className="min-w-0 flex-1"><WeekTotals week={w} /></div>
                {w.can_submit && w.timesheet_id !== null && (
                  <Button loading={submit.isPending} onClick={() => submit.mutate(w.timesheet_id as number)}>
                    <Send aria-hidden className="size-4" />
                    Send week for approval
                  </Button>
                )}
              </div>
              {w.status === "submitted" && <p className="mt-3 t-small text-muted">Waiting for your manager. You cannot change hours until they decide.</p>}
              {w.status === "approved" && <p className="mt-3 t-small text-muted">Approved. This week is closed.</p>}
            </Panel>
          </div>
          <div className="enter"><MyFlexPanel /></div>
        </>
      )}
      <AddHoursDialog key={addFor ?? "closed"} day={addFor} onClose={() => setAddFor(null)} />
    </div>
  );
}
