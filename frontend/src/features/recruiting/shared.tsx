import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, type LinkProps } from "react-router";
import { cn } from "@/lib/cn";
import { api, ApiError } from "@/services/api";
import { SelectField } from "@/components/ui/Fields";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import type { Stage } from "@/services/talent/recruiting";

/** Server message for a failed action, or a plain fallback. */
export const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

/** The form field a server error points at, if any. */
export const errorField = (e: unknown) => (e instanceof ApiError ? e.field : undefined);

type Labelled = Record<string, { label: string; tone: Tone }>;

export const STAGES: Stage[] = ["applied", "screening", "interview", "offer", "hired", "rejected", "withdrawn"];
export const OPEN_STAGES: Stage[] = ["applied", "screening", "interview", "offer", "hired"];

export const STAGE: Labelled = {
  applied: { label: "Applied", tone: "neutral" },
  screening: { label: "Screening", tone: "info" },
  interview: { label: "Interview", tone: "info" },
  offer: { label: "Offer", tone: "warning" },
  hired: { label: "Hired", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
  withdrawn: { label: "Withdrawn", tone: "neutral" },
};

export const REQUISITION_STATUS: Labelled = {
  draft: { label: "Draft", tone: "neutral" },
  pending: { label: "Waiting for approval", tone: "warning" },
  open: { label: "Open", tone: "success" },
  on_hold: { label: "On hold", tone: "warning" },
  closed: { label: "Closed", tone: "neutral" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const INTERVIEW_STATUS: Labelled = {
  scheduled: { label: "Scheduled", tone: "info" },
  completed: { label: "Completed", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const RECOMMENDATION: Labelled = {
  strong_yes: { label: "Strong yes", tone: "success" },
  yes: { label: "Yes", tone: "success" },
  no: { label: "No", tone: "danger" },
  strong_no: { label: "Strong no", tone: "danger" },
};

export const KIND_LABEL: Record<string, string> = {
  screening_call: "Screening call",
  technical: "Technical interview",
  panel: "Panel interview",
  culture: "Culture conversation",
};

export const SOURCE_LABEL: Record<string, string> = {
  referral: "Referral",
  job_board: "Job board",
  agency: "Agency",
  internal: "Internal",
  other: "Other",
};

export const CRITERIA: { key: string; label: string }[] = [
  { key: "technical", label: "Technical skill" },
  { key: "communication", label: "Communication" },
  { key: "collaboration", label: "Collaboration" },
  { key: "motivation", label: "Motivation" },
];

export function Status({ map, value }: { map: Labelled; value: string }) {
  const s = map[value] ?? { label: value, tone: "neutral" as Tone };
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

const date = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const dateTime = new Intl.DateTimeFormat("en-GB", {
  day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC",
});
export const formatDate = (iso: string) => date.format(new Date(iso));
export const formatDateTime = (iso: string) => `${dateTime.format(new Date(iso))} UTC`;

/** An inline message under a form when the server refuses the action. */
export function FormMessage({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="enter rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">
      {children}
    </p>
  );
}

/** A short plain sentence that says why a number is shown, next to the number itself. */
export function Why({ children }: { children: ReactNode }) {
  return <p className="t-small text-muted measure">{children}</p>;
}

/** Find a person by name, then choose them from a list. */
export function PersonPicker({
  value,
  onChange,
  label,
  hint,
  error,
  initialLabel,
}: {
  value: number | null;
  onChange: (id: number | null, name: string | null) => void;
  label: string;
  hint?: string;
  error?: string;
  /** How to show the starting value before the person is found by search. */
  initialLabel?: string;
}) {
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<{ value: string; label: string } | null>(
    value !== null && initialLabel ? { value: String(value), label: initialLabel } : null,
  );
  const found = useQuery({
    queryKey: ["recruiting", "people", q],
    queryFn: () => api.employees({ q: q.trim() || undefined, limit: 30, offset: 0 }),
    staleTime: 30_000,
  });
  const items = found.data?.items ?? [];
  const options = items.map((e) => ({ value: String(e.id), label: `${e.first_name} ${e.last_name}, ${e.job_title}` }));
  if (value !== null && chosen && String(value) === chosen.value && !options.some((o) => o.value === chosen.value)) {
    options.unshift(chosen);
  }
  return (
    <div className="flex flex-col gap-3">
      <TextField
        label={`Find ${label.toLowerCase()}`}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Type a name or job title"
        autoComplete="off"
      />
      <SelectField
        label={label}
        hint={hint}
        error={error}
        value={value === null ? "" : String(value)}
        onChange={(e) => {
          const picked = options.find((o) => o.value === e.target.value) ?? null;
          setChosen(picked);
          onChange(picked ? Number(picked.value) : null, picked ? picked.label : null);
        }}
        placeholder={found.isPending ? "Loading people…" : items.length === 0 ? "No one matches" : "Choose a person"}
        options={options}
        disabled={found.isPending && options.length === 0}
      />
    </div>
  );
}

/** A link that looks like a button, so moving to another page stays a real link. */
export function LinkButton({ variant = "secondary", className, ...rest }: LinkProps & { variant?: "primary" | "secondary" }) {
  return (
    <Link
      className={cn(
        "inline-flex h-9 select-none items-center justify-center gap-2 whitespace-nowrap rounded-md px-4 t-body font-[550]",
        "transition-colors duration-[var(--dur-fast)]",
        variant === "primary"
          ? "bg-accent text-white hover:bg-accent-hover"
          : "border border-line-strong bg-surface text-ink hover:bg-sunken",
        className,
      )}
      {...rest}
    />
  );
}
