import { useMemo, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/services/api";
import { SelectField } from "@/components/ui/Fields";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { cn } from "@/lib/cn";
import {
  performanceApi,
  type Competency,
  type Cycle,
  type Review,
  type ScaleStep,
} from "@/services/talent/performance";

/** Server message for a failed action, or a plain fallback. */
export const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

/** An inline message under a form when the server refuses the action. */
export function FormMessage({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="enter rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">
      {children}
    </p>
  );
}

type StatusMap = Record<string, { label: string; tone: Tone }>;

export function Status({ map, value }: { map: StatusMap; value: string }) {
  const s = map[value] ?? { label: value, tone: "neutral" as Tone };
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

export const CYCLE_STATUS: StatusMap = {
  draft: { label: "Draft", tone: "neutral" },
  goal_setting: { label: "Setting goals", tone: "info" },
  self_review: { label: "Self reviews open", tone: "info" },
  manager_review: { label: "Manager reviews open", tone: "info" },
  calibration: { label: "Calibration", tone: "warning" },
  released: { label: "Released", tone: "success" },
};

/** What each phase asks of people, in one sentence. */
export const CYCLE_HINT: Record<string, string> = {
  draft: "HR has not opened this cycle yet.",
  goal_setting: "Set your goals and record check-ins. Self reviews open next.",
  self_review: "Write your self review. Goals and check-ins stay open.",
  manager_review: "Managers write their reviews. Goals and check-ins stay open.",
  calibration: "HR is checking ratings across teams. Goals are locked.",
  released: "Results are released. This cycle is read-only.",
};

/** The phase a cycle moves to next, as a button label for HR. */
export const NEXT_STEP_LABEL: Record<string, string> = {
  goal_setting: "Open for goal setting",
  self_review: "Open self reviews",
  manager_review: "Open manager reviews",
  calibration: "Start calibration",
  released: "Release results",
};

export const REVIEW_STATUS: StatusMap = {
  not_started: { label: "Not started", tone: "neutral" },
  not_submitted: { label: "Not submitted", tone: "neutral" },
  draft: { label: "Draft saved", tone: "warning" },
  submitted: { label: "Submitted", tone: "success" },
};

export const GOAL_STATUS: StatusMap = {
  active: { label: "Active", tone: "info" },
  done: { label: "Done", tone: "success" },
  dropped: { label: "Dropped", tone: "neutral" },
};

export const KIND_LABEL: Record<string, string> = {
  objective: "Objective",
  key_result: "Key result",
  kpi: "KPI",
};

const dateFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
export const formatDate = (iso: string | null | undefined) => (iso ? dateFormat.format(new Date(iso)) : "");

/** A measured value with its unit, trimmed of trailing zeros. */
export function formatValue(value: number | null | undefined, unit?: string | null): string {
  if (value === null || value === undefined) return "";
  const n = Number.isInteger(value) ? String(value) : String(Math.round(value * 100) / 100);
  return unit ? `${n} ${unit}` : n;
}

export const formatPercent = (pct: number | null | undefined) =>
  pct === null || pct === undefined ? "No measures yet" : `${Math.round(pct)}%`;

/** A bar that always sits next to its number: never a bare bar. */
export function ProgressBar({ pct, label, className }: { pct: number | null | undefined; label: string; className?: string }) {
  const share = pct === null || pct === undefined ? 0 : Math.max(0, Math.min(100, pct));
  return (
    <div
      role="img"
      aria-label={pct === null || pct === undefined ? `${label}: no measures yet` : `${label}: ${Math.round(share)}% complete`}
      className={cn("h-1.5 overflow-hidden rounded-sm bg-sunken", className)}
    >
      <div className="h-full bg-neutral" style={{ width: `${share}%` }} />
    </div>
  );
}

/** The most useful cycle to open first: the newest one that is not released, else the newest. */
export function pickCycle(cycles: Cycle[]): Cycle | undefined {
  return cycles.find((c) => c.status !== "released" && c.status !== "draft") ?? cycles[0];
}

export function useCycles() {
  return useQuery({ queryKey: ["performance", "cycles"], queryFn: performanceApi.cycles });
}

/** Chooses a review cycle. `value` is a cycle id as text; empty means "use the default". */
export function CycleSelect({
  cycles,
  value,
  onChange,
  className,
}: {
  cycles: Cycle[];
  value: string;
  onChange: (id: string) => void;
  className?: string;
}) {
  const effective = value || String(pickCycle(cycles)?.id ?? "");
  return (
    <SelectField
      label="Review cycle"
      className={cn("max-w-72", className)}
      value={effective}
      onChange={(e) => onChange(e.target.value)}
      options={cycles.map((c) => ({ value: String(c.id), label: c.name }))}
    />
  );
}

/** The selected cycle (explicit choice or default) and its id, from a list. */
export function useSelectedCycle(cycles: Cycle[] | undefined, chosen: string) {
  return useMemo(() => {
    if (!cycles || cycles.length === 0) return undefined;
    return cycles.find((c) => String(c.id) === chosen) ?? pickCycle(cycles);
  }, [cycles, chosen]);
}

/**
 * One group of five radio buttons per competency. Native radios, so the arrow keys move
 * inside a group and Tab moves between groups. `idPrefix` keeps ids unique on a page.
 */
export function RatingInputs({
  competencies,
  scale,
  value,
  onChange,
  disabled,
  idPrefix,
}: {
  competencies: Competency[];
  scale: ScaleStep[];
  value: Record<string, number>;
  onChange: (next: Record<string, number>) => void;
  disabled?: boolean;
  idPrefix: string;
}) {
  return (
    <div className="flex flex-col gap-4">
      {competencies.map((c) => (
        <fieldset key={c.key} disabled={disabled} className="flex flex-col gap-1.5">
          <legend className="t-small font-[550] text-ink">{c.label}</legend>
          <div className="flex flex-wrap gap-1.5">
            {scale.map((s) => {
              const id = `${idPrefix}-${c.key}-${s.value}`;
              return (
                <label key={s.value} htmlFor={id} title={s.label} className="cursor-pointer">
                  <input
                    id={id}
                    type="radio"
                    name={`${idPrefix}-${c.key}`}
                    className="peer sr-only"
                    checked={value[c.key] === s.value}
                    onChange={() => onChange({ ...value, [c.key]: s.value })}
                    aria-label={`${c.label}: ${s.value}, ${s.label}`}
                  />
                  <span className="grid h-9 min-w-9 place-items-center rounded-md border border-line-strong bg-surface px-3 t-body tabular transition-colors duration-[var(--dur-fast)] hover:bg-sunken peer-checked:border-ink peer-checked:bg-ink peer-checked:text-surface peer-focus-visible:outline-2 peer-focus-visible:outline-accent peer-disabled:cursor-not-allowed peer-disabled:opacity-50">
                    {s.value}
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>
      ))}
      <p className="t-small text-muted">1 is {scale[0]?.label.toLowerCase()}, {scale.length} is {scale[scale.length - 1]?.label.toLowerCase()}.</p>
    </div>
  );
}

/** A read-only view of a review: ratings with their labels, the overall rating and the comments. */
export function ReviewReadout({
  review,
  competencies,
  scale,
  title,
}: {
  review: Review;
  competencies: Competency[];
  scale: ScaleStep[];
  title: string;
}) {
  const label = (n: number | null | undefined) => scale.find((s) => s.value === n)?.label ?? "";
  return (
    <section className="enter flex flex-col gap-3 rounded-md border border-line bg-surface p-5" aria-label={title}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="t-heading">{title}</h3>
        <Status map={REVIEW_STATUS} value={review.status} />
      </header>
      {review.overall !== null && review.overall !== undefined && (
        <p className="t-body">
          Overall <span className="font-[560] tabular">{review.overall} of 5</span>
          <span className="text-muted"> · {label(review.overall)}</span>
        </p>
      )}
      <dl className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
        {competencies
          .filter((c) => review.ratings[c.key] !== undefined)
          .map((c) => (
            <div key={c.key} className="flex items-baseline justify-between gap-3 border-b border-line py-1">
              <dt className="t-small text-muted">{c.label}</dt>
              <dd className="t-body tabular">
                {review.ratings[c.key]} <span className="t-small text-muted">{label(review.ratings[c.key])}</span>
              </dd>
            </div>
          ))}
      </dl>
      {review.comments && <p className="t-body whitespace-pre-line measure">{review.comments}</p>}
      <p className="t-small text-subtle">
        {review.reviewer_name ? `Written by ${review.reviewer_name}` : ""}
        {review.submitted_at ? ` · submitted ${formatDate(review.submitted_at)}` : ""}
      </p>
    </section>
  );
}
