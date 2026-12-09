import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus, CalendarX } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { timeApi, type FlexArrangement } from "@/services/hr/time";
import { FormMessage, Status, errorText } from "./shared";
import { FLEX_KIND, FLEX_STATUS, WEEKDAYS, dateLong } from "./weeks";

type Kind = "remote_days" | "compressed_week" | "reduced_hours";
const KIND_OPTIONS = Object.entries(FLEX_KIND).map(([value, label]) => ({ value, label }));

export function describeFlex(f: FlexArrangement): string {
  const days = f.weekdays.length ? f.weekdays.map((d) => d.charAt(0) + d.slice(1).toLowerCase()).join(", ") : "";
  const hours = f.weekly_hours ? `${Number(f.weekly_hours)} h a week` : "";
  const when = f.end_date ? `${dateLong(f.start_date)} to ${dateLong(f.end_date)}` : `from ${dateLong(f.start_date)}`;
  return [days, hours, when].filter(Boolean).join(" · ");
}

function RequestDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [kind, setKind] = useState<Kind>("remote_days");
  const [days, setDays] = useState<string[]>([]);
  const [hours, setHours] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const needsHours = kind !== "remote_days";
  const send = useMutation({
    mutationFn: () =>
      timeApi.requestFlex({
        kind,
        weekdays: days as never,
        weekly_hours: needsHours && hours ? Number(hours) : null,
        start_date: start,
        end_date: end || null,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["time", "flex"] });
      toast({ tone: "success", title: "Request sent", body: "Your manager will decide." });
      onOpenChange(false);
      setDays([]);
      setHours("");
      setStart("");
      setEnd("");
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send.mutate();
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Request a flexible arrangement"
      description="Your manager decides. You will see the answer here."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="flex-form" loading={send.isPending} disabled={!start}>Send request</Button>
        </>
      }
    >
      <form id="flex-form" onSubmit={submit} className="flex flex-col gap-4">
        <SelectField label="Arrangement" value={kind} onChange={(e) => setKind(e.target.value as Kind)} options={KIND_OPTIONS} />
        <fieldset className="flex flex-col gap-1.5">
          <legend className="t-small font-[550] text-ink">
            {kind === "remote_days" ? "Remote days" : kind === "compressed_week" ? "Days you work" : "Days (optional)"}
          </legend>
          <div className="flex flex-wrap gap-2">
            {WEEKDAYS.map((d) => (
              <label key={d.value} className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-line-strong bg-surface px-2.5 py-1.5 t-small has-[:checked]:border-ink has-[:checked]:bg-sunken has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent">
                <input
                  type="checkbox"
                  className="size-4 accent-[var(--color-ink)]"
                  checked={days.includes(d.value)}
                  onChange={(e) => setDays((xs) => (e.target.checked ? [...xs, d.value] : xs.filter((x) => x !== d.value)))}
                />
                {d.label}
              </label>
            ))}
          </div>
        </fieldset>
        {needsHours && (
          <TextField label="Hours a week" type="number" inputMode="decimal" min={4} max={60} step={0.5} value={hours} onChange={(e) => setHours(e.target.value)} />
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Starts" type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
          <TextField label="Ends (optional)" type="date" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} />
        </div>
        {send.isError && <FormMessage>{errorText(send.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

/** Ends an approved arrangement today. Past days stay as they were. */
function EndButton({ flex }: { flex: FlexArrangement }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const end = useMutation({
    mutationFn: () => timeApi.endFlex(flex.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["time", "flex"] });
      toast({ tone: "success", title: "Arrangement ended", body: "It stops today. Earlier days are unchanged." });
      setConfirm(false);
    },
  });
  return (
    <div className="flex flex-col items-end gap-1.5">
      {confirm ? (
        <div className="enter flex items-center gap-2" role="group" aria-label={`End ${FLEX_KIND[flex.kind] ?? flex.kind}`}>
          <Button variant="secondary" size="sm" onClick={() => setConfirm(false)}>Keep it</Button>
          <Button variant="danger" size="sm" loading={end.isPending} onClick={() => end.mutate()}>End today</Button>
        </div>
      ) : (
        <Button variant="ghost" size="sm" onClick={() => setConfirm(true)} aria-label={`End ${FLEX_KIND[flex.kind] ?? flex.kind}`}>
          <CalendarX aria-hidden className="size-4" />
          End
        </Button>
      )}
      {end.isError && <FormMessage>{errorText(end.error)}</FormMessage>}
    </div>
  );
}

/** My flexible arrangements, with a button to ask for a new one. */
export function MyFlexPanel() {
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ["time", "flex", "mine"], queryFn: () => timeApi.flex({}) });
  return (
    <Panel
      title="Flexible work"
      description="Remote days, a compressed week or reduced hours. Your manager decides each request."
      actions={
        <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
          <CalendarPlus aria-hidden className="size-4" />
          Request
        </Button>
      }
    >
      {q.isPending && <Skeleton className="h-10 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data?.length === 0 && (
        <EmptyState title="No arrangements yet">Ask for remote days or a different weekly pattern when you need one.</EmptyState>
      )}
      {q.data && q.data.length > 0 && (
        <ul className="divide-y divide-line">
          {q.data.map((f) => (
            <li key={f.id} className="enter flex flex-wrap items-start justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="t-body font-[560]">{FLEX_KIND[f.kind] ?? f.kind}</p>
                <p className="t-small text-muted">{describeFlex(f)}</p>
                {f.decision_note && <p className="t-small text-muted">Manager note: {f.decision_note}</p>}
              </div>
              <div className="flex items-start gap-3">
                <Status map={FLEX_STATUS} value={f.status} />
                {f.can_end && <EndButton flex={f} />}
              </div>
            </li>
          ))}
        </ul>
      )}
      <RequestDialog open={open} onOpenChange={setOpen} />
    </Panel>
  );
}
