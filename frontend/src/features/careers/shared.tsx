import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { ApiError, api } from "@/services/api";
import { SelectField } from "@/components/ui/Fields";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import type { NominationStatus, Readiness } from "@/services/talent/career";

export const KEY = ["careers"] as const;

/** Server message for a failed action, or a plain fallback. */
export const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

export const LEVELS = [1, 2, 3, 4, 5] as const;
export const LEVEL_NAME: Record<number, string> = { 1: "Aware", 2: "Basic", 3: "Working", 4: "Advanced", 5: "Expert" };
export const levelOptions = LEVELS.map((n) => ({ value: String(n), label: `${n}: ${LEVEL_NAME[n]}` }));
export const weightOptions = LEVELS.map((n) => ({ value: String(n), label: n === 1 ? "1: minor" : n === 5 ? "5: key" : String(n) }));

/** Dates arrive as ISO strings; show them without a time zone shift. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

/** An inline message under a form when the server refuses the action. */
export function FormMessage({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="enter rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">
      {children}
    </p>
  );
}

/** Small links between the four career screens. Each shows only for a permission the person has. */
export function CareerLinks({ current, can }: { current: "paths" | "openings" | "potential" | "succession"; can: (p: "career:team" | "career:manage") => boolean }) {
  const items: { id: typeof current; to: string; label: string; show: boolean }[] = [
    { id: "paths", to: "/careers", label: "Paths and my target", show: true },
    { id: "openings", to: "/careers/openings", label: "Internal openings", show: true },
    { id: "potential", to: "/careers/potential", label: "High potential", show: can("career:team") },
    { id: "succession", to: "/careers/succession", label: "Succession", show: can("career:manage") },
  ];
  return (
    <nav aria-label="Career screens" className="flex flex-wrap gap-x-5 gap-y-1">
      {items
        .filter((i) => i.show)
        .map((i) =>
          i.id === current ? (
            <span key={i.id} aria-current="page" className="t-small font-[600] text-ink">{i.label}</span>
          ) : (
            <Link key={i.id} to={i.to} className="t-small font-[550] text-accent hover:underline">{i.label}</Link>
          ),
        )}
    </nav>
  );
}

/**
 * A readiness score is always a number with its reason, never a bare bar (DESIGN_SYSTEM).
 * The fill grows with the same spring as `.enter` (--enter-time and --enter-ease come from
 * the "soft, quick" model in motion.css); reduced motion removes the transition.
 */
export function ReadinessMeter({ pct, label, reason }: { pct: number; label: string; reason?: ReactNode }) {
  const fill = useRef<HTMLDivElement>(null);
  // The fill starts empty and grows to the score after the first paint (a DOM write, no state).
  useEffect(() => {
    if (fill.current) fill.current.style.width = `${pct}%`;
  }, [pct]);
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <div className="flex items-center gap-3">
        <div
          role="meter"
          aria-label={label}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(pct)}
          className="h-1.5 w-28 shrink-0 overflow-hidden rounded-full bg-line"
        >
          <div
            ref={fill}
            className="h-full w-0 rounded-full bg-ink transition-[width] duration-[var(--enter-time)] ease-[var(--enter-ease)] motion-reduce:transition-none"
          />
        </div>
        <span className="tabular t-body font-[550]">{Math.round(pct)}%</span>
      </div>
      {reason && <p className="t-small text-muted">{reason}</p>}
    </div>
  );
}

export const READINESS_TEXT: Record<Readiness, string> = {
  ready_now: "Ready now",
  one_to_two_years: "In 1 to 2 years",
  later: "In 3 or more years",
};
export const readinessOptions = (Object.keys(READINESS_TEXT) as Readiness[]).map((k) => ({ value: k, label: READINESS_TEXT[k] }));
const readinessTone: Record<Readiness, Tone> = { ready_now: "success", one_to_two_years: "info", later: "neutral" };

export function ReadinessPill({ level }: { level: Readiness }) {
  return <StatusPill tone={readinessTone[level]}>{READINESS_TEXT[level]}</StatusPill>;
}

const nominationTone: Record<NominationStatus, Tone> = { nominated: "info", confirmed: "success", declined: "neutral", withdrawn: "neutral" };
const nominationText: Record<NominationStatus, string> = {
  nominated: "Waiting for HR",
  confirmed: "Confirmed by HR",
  declined: "Declined by HR",
  withdrawn: "Withdrawn",
};

export function NominationPill({ status }: { status: string }) {
  const known = status as NominationStatus;
  return <StatusPill tone={nominationTone[known] ?? "neutral"}>{nominationText[known] ?? status}</StatusPill>;
}

const stageTone: Record<string, Tone> = { applied: "info", screening: "info", interview: "warning", offer: "warning", hired: "success", rejected: "neutral", withdrawn: "neutral" };
const stageLabel: Record<string, string> = { applied: "Applied", screening: "Screening", interview: "Interview", offer: "Offer made", hired: "Hired", rejected: "Closed without an offer", withdrawn: "Withdrawn" };

export function StagePill({ stage }: { stage: string }) {
  return <StatusPill tone={stageTone[stage] ?? "neutral"}>{stageLabel[stage] ?? stage}</StatusPill>;
}

/** Find a person by name, then choose them from a list. Used by HR and manager forms. */
export function PersonPicker({
  value,
  onChange,
  label = "Person",
  searchLabel,
}: {
  value: number | null;
  onChange: (id: number | null, label?: string) => void;
  label?: string;
  searchLabel?: string;
}) {
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<{ value: string; label: string } | null>(null);
  const found = useQuery({
    queryKey: [...KEY, "people", q],
    queryFn: () => api.employees({ q: q.trim() || undefined, limit: 30, offset: 0 }),
    staleTime: 30_000,
  });
  const items = found.data?.items ?? [];
  const options = items.map((e) => ({ value: String(e.id), label: `${e.first_name} ${e.last_name}, ${e.job_title}` }));
  if (value !== null && chosen && String(value) === chosen.value && !options.some((o) => o.value === chosen.value)) options.unshift(chosen);
  return (
    <div className="flex flex-col gap-3">
      <TextField label={searchLabel ?? `Find ${label.toLowerCase()}`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type a name or job title" autoComplete="off" />
      <SelectField
        label={label}
        value={value === null ? "" : String(value)}
        onChange={(e) => {
          const picked = options.find((o) => o.value === e.target.value) ?? null;
          setChosen(picked);
          onChange(picked ? Number(picked.value) : null, picked?.label);
        }}
        placeholder={found.isPending ? "Loading people…" : items.length === 0 ? "No one matches" : "Choose a person"}
        options={options}
        disabled={found.isPending && options.length === 0}
      />
    </div>
  );
}

/** A short list of what is missing, in words: "SQL: you are at 2, the step needs 3". Level 0 means no current level is on record. */
export function missingText(items: { skill_name: string; required: number; current: number }[], limit = 3): string {
  if (items.length === 0) return "Every required skill is met.";
  const head = items.slice(0, limit).map((m) => `${m.skill_name} (${m.current > 0 ? `you are at ${m.current}` : "no current level"}, needs ${m.required})`);
  const more = items.length > limit ? ` and ${items.length - limit} more` : "";
  return `Missing: ${head.join("; ")}${more}.`;
}
