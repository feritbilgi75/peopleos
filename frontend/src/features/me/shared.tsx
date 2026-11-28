/**
 * Small pieces shared by the self-service screens (WP-1e): dates, labels, the touch-size rule,
 * the entrance order and the section layout.
 */
import type { CSSProperties, ReactNode } from "react";
import { Link } from "react-router";
import { ApiError } from "@/services/api";
import { cn } from "@/lib/cn";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";

/** "3 Mar 2026". A date-only string is a calendar day, so it is read as UTC (no one-day shift). */
export const day = (v?: string | null): string => {
  if (!v) return "—";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: v.length === 10 ? "UTC" : undefined });
};

export const dayShort = (v: string): string =>
  new Date(`${v}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/** "23 – 29 Nov" for the week between two dates. */
export const weekRange = (start: string, end: string): string => `${dayShort(start)} – ${dayShort(end)}`;

/** 2,310 minutes become "38 h 30 min". */
export function hoursLabel(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

/** Days arrive as decimal strings ("10.0"). Whole numbers lose the ".0". */
export const days = (v: string | number | null | undefined): string => {
  if (v === null || v === undefined) return "—";
  const n = Number(v);
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
};

export const sizeLabel = (bytes: number): string =>
  bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

export const errorText = (e: unknown): string => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

export const LEAVE_TYPE: Record<string, string> = { annual: "Annual leave", sick: "Sick leave", personal: "Personal leave" };
export const EMPLOYMENT_TYPE: Record<string, string> = { full_time: "Full time", part_time: "Part time", contractor: "Contractor" };
export const CONTRACT_TYPE: Record<string, string> = { permanent: "Permanent", fixed_term: "Fixed term", internship: "Internship" };
export const DOCUMENT_CATEGORY: Record<string, string> = { contract: "Contract", id_copy: "ID copy", certificate: "Certificate", payslip: "Payslip", other: "Other" };
export const FLEX_KIND: Record<string, string> = { remote_days: "Remote days", compressed_week: "Compressed week", reduced_hours: "Reduced hours" };
export const WEEKDAY: Record<string, string> = { MON: "Mon", TUE: "Tue", WED: "Wed", THU: "Thu", FRI: "Fri", SAT: "Sat", SUN: "Sun" };

export const WEEK_STATUS: Record<string, { label: string; tone: Tone }> = {
  none: { label: "No hours yet", tone: "neutral" },
  draft: { label: "Draft", tone: "neutral" },
  submitted: { label: "Waiting for approval", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Sent back", tone: "danger" },
};

export function WeekStatus({ status }: { status: string }) {
  const s = WEEK_STATUS[status] ?? { label: status, tone: "neutral" as Tone };
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

/**
 * Touch size on a phone: every control inside is at least 44 px tall below the `sm` breakpoint.
 * Wrap a page or a dialog form in it. The shared field components keep their desktop height.
 */
export const TOUCH =
  "max-sm:[&_button]:min-h-[44px] max-sm:[&_a]:min-h-[44px] max-sm:[&_select]:min-h-[44px] max-sm:[&_textarea]:min-h-[44px] " +
  "max-sm:[&_input:not([type=file])]:min-h-[44px] max-sm:[&_input[type=file]]:min-h-[44px]";

/**
 * Entrance order. Each item enters a little after the one above it. The step is 8% of the
 * entrance time token (itself the settle time of the "soft, quick" spring in styles/motion.css),
 * so the order follows the model and no time is chosen by hand. Reduced motion turns it off.
 */
export const stagger = (index: number): CSSProperties => ({
  animationDelay: `calc(var(--enter-time) * ${Math.min(index, 8) * 0.08})`,
});

/** One block of a page: a heading and its content, divided from the next block by a hairline. */
export function Section({
  id,
  title,
  description,
  actions,
  index = 0,
  children,
}: {
  id: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  index?: number;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="enter flex flex-col gap-3 border-t border-line pt-6" style={stagger(index)}>
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <h2 id={id} className="t-heading">{title}</h2>
          {description && <p className="t-small text-muted measure">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}

/** Label and value pairs as a definition list. Two columns from `sm`, one column on a phone. */
export function Facts({ items }: { items: { label: string; value: ReactNode }[] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-10 gap-y-3 sm:grid-cols-2">
      {items.map((i) => (
        <div key={i.label} className="min-w-0">
          <dt className="t-small text-muted">{i.label}</dt>
          <dd className="t-body break-words">{i.value}</dd>
        </div>
      ))}
    </dl>
  );
}

const linkButton =
  "inline-flex min-h-[44px] items-center justify-center gap-2 rounded-md px-4 t-body font-[550] whitespace-nowrap sm:min-h-9";

/** A link that looks like a button. Full width on a phone so it is easy to hit. */
export function LinkButton({ to, children, primary = false, className }: { to: string; children: ReactNode; primary?: boolean; className?: string }) {
  return (
    <Link
      to={to}
      className={cn(
        linkButton,
        "max-sm:w-full",
        primary ? "bg-accent text-white hover:bg-accent-hover" : "border border-line-strong bg-surface text-ink hover:bg-sunken",
        className,
      )}
    >
      {children}
    </Link>
  );
}

export function FormMessage({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="enter rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">
      {children}
    </p>
  );
}

export const PHONE_PATTERN = /^\+?[0-9][0-9 ()-]{4,30}$/;
export const PHONE_MESSAGE = "Enter a phone number like +90 532 555 0101.";
