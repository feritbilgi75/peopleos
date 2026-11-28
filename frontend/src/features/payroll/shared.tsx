import type { ReactNode } from "react";
import { ApiError } from "@/services/api";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";

/** Shown on every payroll screen. The server sends the same text as `data_notice`. */
export const DEFAULT_NOTICE = "Fictional demo data. Rates are simplified and not legal payroll advice.";

const moneyFormat = new Intl.NumberFormat("en-GB", { style: "currency", currency: "TRY" });
/** Display only: amounts are strings from the server and are never added up in the browser. */
export const money = (v: string | number) => moneyFormat.format(Number(v));

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** "2026-11" becomes "November 2026". Anything that is not YYYY-MM is returned as it is. */
export function formatPeriod(period: string): string {
  const m = /^(\d{4})-(0[1-9]|1[0-2])$/.exec(period);
  return m ? `${MONTHS[Number(m[2]) - 1]} ${m[1]}` : period;
}

export const PERIOD_PATTERN = /^\d{4}-(0[1-9]|1[0-2])$/;

/** The month after a YYYY-MM period. */
export function nextPeriod(period: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(period);
  if (!m) return period;
  const month = Number(m[2]);
  return month === 12 ? `${Number(m[1]) + 1}-01` : `${m[1]}-${String(month + 1).padStart(2, "0")}`;
}

export const RUN_STATUS: Record<string, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "neutral" },
  calculated: { label: "Calculated, awaiting approval", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
};

export function RunStatusPill({ status }: { status: string }) {
  const s = RUN_STATUS[status] ?? { label: status, tone: "neutral" as Tone };
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

export const errorMessage = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

export function DataNotice({ text }: { text?: string }) {
  return <p className="t-small text-muted measure">{text ?? DEFAULT_NOTICE}</p>;
}

/** Totals as a plain definition list on one line (wraps on a phone), not a grid of cards. */
export function Facts({ items }: { items: { label: string; value: ReactNode }[] }) {
  return (
    <dl className="flex flex-wrap gap-x-10 gap-y-3">
      {items.map((i) => (
        <div key={i.label}>
          <dt className="t-small text-muted">{i.label}</dt>
          <dd className="t-heading tabular">{i.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export const linkClass = "text-accent hover:underline";
