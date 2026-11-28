import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { TextField } from "@/components/ui/TextField";
import { recruitingApi, type InterviewKind } from "@/services/talent/recruiting";
import { FormMessage, KIND_LABEL, PersonPicker, errorText } from "./shared";

const MAX_PANEL = 5;

/** HR schedules an interview and names the panel (1 to 5 people). Panelists get a notification. */
export function ScheduleInterviewDialog({
  applicationId,
  open,
  onOpenChange,
  onDone,
}: {
  applicationId: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onDone: () => void;
}) {
  const [kind, setKind] = useState<InterviewKind>("technical");
  const [when, setWhen] = useState("");
  const [duration, setDuration] = useState("45");
  const [panel, setPanel] = useState<{ id: number; name: string }[]>([]);
  const [pick, setPick] = useState<{ id: number; name: string } | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);

  const schedule = useMutation({
    mutationFn: () =>
      recruitingApi.scheduleInterview(applicationId, {
        kind,
        scheduled_at: new Date(when).toISOString(),
        duration_min: Number(duration),
        panelist_employee_ids: panel.map((p) => p.id),
      }),
    onSuccess: onDone,
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    if (!when) return setLocalError("Choose the date and time.");
    if (panel.length === 0) return setLocalError("Add at least one person to the panel.");
    schedule.mutate();
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Schedule an interview"
      description="Panelists see the CV summary and the skills of the role. They do not see the screening score or other people's feedback."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="schedule-interview" loading={schedule.isPending}>Schedule</Button>
        </>
      }
    >
      <form id="schedule-interview" onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <SelectField label="Kind of interview" value={kind} onChange={(e) => setKind(e.target.value as InterviewKind)} options={Object.entries(KIND_LABEL).map(([value, label]) => ({ value, label }))} />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Date and time" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} hint="In your local time." />
          <SelectField label="Length" value={duration} onChange={(e) => setDuration(e.target.value)} options={["30", "45", "60", "90", "120"].map((v) => ({ value: v, label: `${v} minutes` }))} />
        </div>
        <fieldset className="flex flex-col gap-3">
          <legend className="t-small font-[550]">Panel ({panel.length} of {MAX_PANEL})</legend>
          {panel.length > 0 && (
            <ul className="flex flex-wrap gap-2" aria-label="Panel">
              {panel.map((p) => (
                <li key={p.id} className="enter inline-flex items-center gap-1 rounded-sm bg-sunken py-1 pl-2 pr-1 t-small">
                  {p.name.split(",")[0]}
                  <button type="button" aria-label={`Remove ${p.name.split(",")[0]} from the panel`} className="grid size-6 place-items-center rounded-sm text-muted hover:bg-line hover:text-ink" onClick={() => setPanel((xs) => xs.filter((x) => x.id !== p.id))}>
                    <X aria-hidden className="size-3.5" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {panel.length < MAX_PANEL && (
            <>
              <PersonPicker key={panel.length} label="Panelist" value={pick?.id ?? null} onChange={(id, name) => setPick(id === null ? null : { id, name: name ?? "" })} />
              <Button type="button" variant="secondary" size="sm" className="self-start" disabled={!pick || panel.some((p) => p.id === pick.id)} onClick={() => { if (pick) { setPanel((xs) => [...xs, pick]); setPick(null); } }}>
                <Plus aria-hidden className="size-4" />
                Add to panel
              </Button>
            </>
          )}
        </fieldset>
        {localError && <FormMessage>{localError}</FormMessage>}
        {schedule.isError && <FormMessage>{errorText(schedule.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

/**
 * The hire or reject decision, made by a person. The reason is required and stays on the
 * record. A hire needs a start date and starts the joiner process in the lifecycle module.
 */
export function DecisionDialog({
  applicationId,
  applicantName,
  open,
  onOpenChange,
  onDone,
}: {
  applicationId: number;
  applicantName: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const [outcome, setOutcome] = useState<"hire" | "reject">("hire");
  const [reason, setReason] = useState("");
  const [start, setStart] = useState("");
  const today = new Date().toISOString().slice(0, 10);
  const decide = useMutation({
    mutationFn: () => recruitingApi.decide(applicationId, { outcome, reason: reason.trim(), start_date: outcome === "hire" ? start : undefined }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["recruiting"] });
      onDone();
    },
  });
  const ready = reason.trim().length >= 3 && (outcome === "reject" || start !== "");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) decide.mutate();
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Decision for ${applicantName}`}
      description="This is your decision. The screening score and the feedback are advice only. A decision cannot be changed."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="decision-form" variant={outcome === "reject" ? "danger" : "primary"} loading={decide.isPending} disabled={!ready}>
            {outcome === "hire" ? "Record the hire" : "Record the rejection"}
          </Button>
        </>
      }
    >
      <form id="decision-form" onSubmit={submit} className="flex flex-col gap-4">
        <fieldset className="flex gap-6">
          <legend className="mb-1.5 t-small font-[550]">Outcome</legend>
          <label className="flex items-center gap-2 t-body">
            <input type="radio" name="outcome" className="accent-[var(--color-accent)]" checked={outcome === "hire"} onChange={() => setOutcome("hire")} />
            Hire
          </label>
          <label className="flex items-center gap-2 t-body">
            <input type="radio" name="outcome" className="accent-[var(--color-accent)]" checked={outcome === "reject"} onChange={() => setOutcome("reject")} />
            Reject
          </label>
        </fieldset>
        {outcome === "hire" && <TextField label="Start date" type="date" min={today} value={start} onChange={(e) => setStart(e.target.value)} />}
        <TextAreaField label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={4} maxLength={1000} hint="Required. At least 3 characters." />
        {decide.isError && <FormMessage>{errorText(decide.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}
