import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { TextAreaField } from "@/components/ui/Fields";
import type { Competency, Review, ReviewInput, ScaleStep } from "@/services/talent/performance";
import { FormMessage, RatingInputs, errorText } from "./shared";

const hasError = (e: unknown) => e !== null && e !== undefined && e !== false;

/**
 * One group of labelled radio buttons for the overall rating. Native radios, so the
 * arrow keys move inside the group. The label sits beside the number, never only a colour.
 */
export function OverallChoice({
  scale,
  value,
  onChange,
  disabled,
  idPrefix,
  legend = "Overall rating",
}: {
  scale: ScaleStep[];
  value: number | null;
  onChange: (next: number) => void;
  disabled?: boolean;
  idPrefix: string;
  legend?: string;
}) {
  return (
    <fieldset disabled={disabled} className="flex flex-col gap-1.5">
      <legend className="t-small font-[550] text-ink">{legend}</legend>
      <div className="flex flex-wrap gap-1.5">
        {scale.map((s) => {
          const id = `${idPrefix}-overall-${s.value}`;
          return (
            <label key={s.value} htmlFor={id} className="cursor-pointer">
              <input
                id={id}
                type="radio"
                name={`${idPrefix}-overall`}
                className="peer sr-only"
                checked={value === s.value}
                onChange={() => onChange(s.value)}
                aria-label={`${legend}: ${s.value}, ${s.label}`}
              />
              <span className="inline-flex h-9 items-center gap-2 rounded-md border border-line-strong bg-surface px-3 t-body transition-colors duration-[var(--dur-fast)] hover:bg-sunken peer-checked:border-ink peer-checked:bg-ink peer-checked:text-surface peer-focus-visible:outline-2 peer-focus-visible:outline-accent peer-disabled:cursor-not-allowed peer-disabled:opacity-50">
                <span className="tabular font-[560]">{s.value}</span>
                <span className="t-small">{s.label}</span>
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

/**
 * The form for a self review or a manager review. It saves a draft, or sends the review
 * once an overall rating is chosen. A sent review cannot change, so sending asks first.
 */
export function ReviewForm({
  competencies,
  scale,
  initial,
  kind,
  onSave,
  busy,
  error,
  disabled,
}: {
  competencies: Competency[];
  scale: ScaleStep[];
  initial: Review | null;
  kind: "self" | "manager";
  onSave: (body: ReviewInput) => void;
  busy?: boolean;
  error?: unknown;
  disabled?: boolean;
}) {
  const [ratings, setRatings] = useState<Record<string, number>>(initial?.ratings ?? {});
  const [overall, setOverall] = useState<number | null>(initial?.overall ?? null);
  const [comments, setComments] = useState(initial?.comments ?? "");
  const [confirming, setConfirming] = useState(false);
  const [last, setLast] = useState<"draft" | "submit" | null>(null);
  const prefix = `review-${kind}`;
  const locked = disabled || busy;

  const send = (submit: boolean) => {
    setLast(submit ? "submit" : "draft");
    onSave({ ratings, overall, comments: comments.trim() || null, submit });
  };
  const saveDraft = (e: FormEvent) => {
    e.preventDefault();
    send(false);
  };

  return (
    <form onSubmit={saveDraft} className="enter flex flex-col gap-5 rounded-md border border-line bg-surface p-5" aria-label={kind === "self" ? "Your self review" : "Manager review"}>
      <RatingInputs competencies={competencies} scale={scale} value={ratings} onChange={setRatings} disabled={locked} idPrefix={prefix} />
      <OverallChoice scale={scale} value={overall} onChange={setOverall} disabled={locked} idPrefix={prefix} />
      <TextAreaField
        label="Comments"
        value={comments}
        onChange={(e) => setComments(e.target.value)}
        maxLength={4000}
        rows={5}
        disabled={locked}
        hint={kind === "self" ? "Describe your work in this cycle." : "Describe this person's work in this cycle."}
      />
      {hasError(error) && <FormMessage>{errorText(error)}</FormMessage>}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" variant="secondary" disabled={disabled || (busy && last !== "draft")} loading={busy && last === "draft"}>
          Save draft
        </Button>
        <Button type="button" disabled={disabled || overall === null || (busy && last !== "submit")} loading={busy && last === "submit"} onClick={() => setConfirming(true)}>
          Submit review
        </Button>
        {overall === null && <p className="t-small text-muted">Choose an overall rating to submit.</p>}
      </div>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={kind === "self" ? "Submit your review?" : "Submit this review?"}
        body="You cannot change it after you submit."
        confirmLabel="Submit review"
        busy={busy}
        onConfirm={() => {
          setConfirming(false);
          send(true);
        }}
      />
    </form>
  );
}

/** HR sets the final rating and says why. The note needs at least three characters. */
export function CalibrationForm({
  scale,
  initialOverall,
  onSave,
  busy,
  error,
}: {
  scale: ScaleStep[];
  initialOverall: number | null;
  onSave: (overall: number, note: string) => void;
  busy?: boolean;
  error?: unknown;
}) {
  const [overall, setOverall] = useState<number | null>(initialOverall);
  const [note, setNote] = useState("");
  const ready = overall !== null && note.trim().length >= 3;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) onSave(overall, note.trim());
  };
  return (
    <form onSubmit={submit} className="enter flex flex-col gap-5 rounded-md border border-line bg-surface p-5" aria-label="Calibration">
      <OverallChoice scale={scale} value={overall} onChange={setOverall} disabled={busy} idPrefix="calibrate" legend="Final rating" />
      <TextAreaField
        label="Reason for the rating"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        minLength={3}
        maxLength={500}
        rows={3}
        disabled={busy}
        hint="At least 3 characters. Say why the rating changes or stays."
      />
      {hasError(error) && <FormMessage>{errorText(error)}</FormMessage>}
      <div>
        <Button type="submit" disabled={!ready} loading={busy}>
          Save calibration
        </Button>
      </div>
    </form>
  );
}
