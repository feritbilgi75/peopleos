import { useState } from "react";
import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Send } from "lucide-react";
import { api, type Instance } from "@/services/api";
import { timeApi } from "@/services/hr/time";
import type { EssAlert, EssBalance, EssOpenItem, EssShortcut, EssWeek } from "@/services/hr/ess";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { STATE_LABEL, STATE_TONE } from "@/features/requests/labels";
import { OPEN_ITEM_LABEL, alertView } from "./alerts";
import { LEAVE_TYPE, LinkButton, WeekStatus, day, days, errorText, hoursLabel, stagger, weekRange } from "./shared";

export function AlertList({ alerts }: { alerts: EssAlert[] }) {
  return (
    <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
      {alerts.map((a, i) => {
        const v = alertView(a);
        return (
          <li key={`${a.kind}-${a.subject}`} className="enter flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between" style={stagger(i)}>
            <div className="flex min-w-0 flex-col items-start gap-1.5">
              <StatusPill tone={v.tone}>{v.pill}</StatusPill>
              <p className="t-body">{v.text}</p>
            </div>
            <Link to={a.path} className="inline-flex min-h-[44px] items-center gap-1.5 t-small font-[550] text-accent hover:underline sm:min-h-9">
              {v.linkLabel}
              <ArrowRight aria-hidden className="size-3.5" />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** Shortcuts the server offers. Leave and HR requests open the Module 4 forms; hours are sent in place. */
export function ShortcutBar({ shortcuts, week }: { shortcuts: EssShortcut[]; week: EssWeek }) {
  const links = shortcuts.filter((s) => s.key !== "submit_timesheet" && s.enabled);
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
      {links.map((s, i) => (
        <LinkButton key={s.key} to={s.path} primary={i === 0}>
          {s.label}
        </LinkButton>
      ))}
      <SubmitWeek week={week} enabled={shortcuts.some((s) => s.key === "submit_timesheet" && s.enabled)} />
    </div>
  );
}

function SubmitWeek({ week, enabled }: { week: EssWeek; enabled: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const send = useMutation({
    mutationFn: () => timeApi.submit(week.timesheet_id as number),
    onSuccess: async () => {
      setOpen(false);
      toast({ tone: "success", title: "Hours sent", body: "Your manager can approve them now." });
      await qc.invalidateQueries({ queryKey: ["ess"] });
    },
    onError: (e) => {
      setOpen(false);
      toast({ tone: "error", title: "Hours not sent", body: errorText(e) });
    },
  });
  if (!enabled || week.timesheet_id === null) return null;
  return (
    <>
      <Button variant="secondary" className="min-h-[44px] max-sm:w-full sm:min-h-9" onClick={() => setOpen(true)}>
        <Send aria-hidden className="size-4" />
        Send this week's hours
      </Button>
      <ConfirmDialog
        open={open}
        onOpenChange={setOpen}
        title="Send this week's hours?"
        body={`Your manager gets ${week.week} (${hoursLabel(week.total_minutes)}) to approve. You can't change the week until they answer.`}
        confirmLabel="Send hours"
        busy={send.isPending}
        onConfirm={() => send.mutate()}
      />
    </>
  );
}

export function LeaveRows({ balances }: { balances: EssBalance[] }) {
  if (balances.length === 0) return <p className="t-body text-muted">No leave balances for this year yet.</p>;
  return (
    <ul className="flex flex-col gap-4">
      {balances.map((b, i) => {
        const entitled = Number(b.entitled_days);
        const left = Number(b.remaining_days);
        const pct = entitled > 0 ? Math.max(0, Math.min(100, (left / entitled) * 100)) : 0;
        return (
          <li key={b.leave_type} className="enter flex flex-col gap-1.5" style={stagger(i)}>
            <div className="flex flex-wrap items-baseline justify-between gap-x-4">
              <span className="t-body font-[560]">{LEAVE_TYPE[b.leave_type] ?? b.leave_type}</span>
              <span className="t-body tabular">
                {days(b.remaining_days)} of {days(b.entitled_days)} days left
              </span>
            </div>
            <div aria-hidden className="h-1.5 w-full overflow-hidden rounded-sm bg-sunken">
              <div className="h-full rounded-sm bg-muted" style={{ width: `${pct}%` }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function WeekBlock({ week }: { week: EssWeek }) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p className="t-body font-[560]">{week.week} <span className="font-normal text-muted">({weekRange(week.week_start, week.week_end)})</span></p>
        <WeekStatus status={week.status} />
        {week.clocked_in && <StatusPill tone="info">Clocked in</StatusPill>}
      </div>
      <p className="t-body tabular">
        {hoursLabel(week.total_minutes)} <span className="text-muted">of {hoursLabel(week.weekly_limit_minutes)} before overtime</span>
        {week.overtime_minutes > 0 && <span className="text-muted">, overtime {hoursLabel(week.overtime_minutes)}</span>}
      </p>
      {week.status === "rejected" && week.decision_note && (
        <p className="t-small text-muted">Your manager wrote: {week.decision_note}</p>
      )}
      <Link to="/time" className="inline-flex min-h-[44px] w-fit items-center gap-1.5 t-small font-[550] text-accent hover:underline sm:min-h-9">
        Open my time
        <ArrowRight aria-hidden className="size-3.5" />
      </Link>
    </div>
  );
}

const OPEN_STATES = new Set(["submitted", "pending_approval", "in_progress"]);

/** Waiting items from Module 1 (the server) next to the requests from Module 4 (read here). */
export function OpenRequests({ items }: { items: EssOpenItem[] }) {
  const mine = useQuery({ queryKey: ["requests", "mine"], queryFn: api.myRequests });
  const open: Instance[] = (mine.data ?? []).filter((i) => OPEN_STATES.has(i.state));
  if (mine.isPending && items.length === 0) return <p className="t-body text-muted" aria-busy="true">Loading your requests…</p>;
  if (items.length === 0 && open.length === 0) {
    return (
      <p className="t-body text-muted">
        Nothing is waiting on anyone.{mine.isError && " (Your leave and HR requests could not be loaded.)"}
      </p>
    );
  }
  return (
    <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
      {items.map((it, i) => {
        const meta = OPEN_ITEM_LABEL[it.kind];
        return (
          <li key={`${it.kind}-${i}`} className="enter flex flex-col gap-1 px-4 py-3 sm:flex-row sm:items-center sm:justify-between" style={stagger(i)}>
            <div>
              <Link to={it.path} className="inline-flex items-center t-body font-[560] hover:text-accent">{it.label}</Link>
              {it.since && <p className="t-small text-muted">Sent {day(it.since)}</p>}
            </div>
            <StatusPill tone={meta?.tone ?? "neutral"}>{meta?.status ?? it.status}</StatusPill>
          </li>
        );
      })}
      {open.map((r, i) => (
        <li key={`req-${r.id}`} className="enter flex flex-col gap-1 px-4 py-3 sm:flex-row sm:items-center sm:justify-between" style={stagger(items.length + i)}>
          <div className="min-w-0">
            <Link to={`/requests/${r.id}`} className="inline-flex items-center t-body font-[560] hover:text-accent">{r.title}</Link>
            <p className="t-small text-muted">{r.definition_name}{r.current_task ? `, now with ${r.current_task}` : ""}</p>
          </div>
          <StatusPill tone={STATE_TONE[r.state] ?? "neutral"}>{STATE_LABEL[r.state] ?? r.state}</StatusPill>
        </li>
      ))}
    </ul>
  );
}
