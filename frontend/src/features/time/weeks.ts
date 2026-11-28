/** Pure helpers for the time screens: ISO weeks, durations and the words shown for each status. */
import type { Tone } from "@/components/ui/StatusPill";

const DAY_MS = 86_400_000;

/** ISO week of a calendar date (week 1 holds the first Thursday). Dates are read as UTC. */
export function isoWeekOf(date: Date): { year: number; week: number } {
  const d = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate()));
  const dayNumber = d.getUTCDay() || 7; // Monday = 1 … Sunday = 7
  d.setUTCDate(d.getUTCDate() + 4 - dayNumber); // the Thursday of this week
  const yearStart = Date.UTC(d.getUTCFullYear(), 0, 1);
  return { year: d.getUTCFullYear(), week: Math.ceil(((d.getTime() - yearStart) / DAY_MS + 1) / 7) };
}

export const weekKey = (year: number, week: number) => `${year}-W${String(week).padStart(2, "0")}`;

export function currentWeekKey(now: Date = new Date()): string {
  const { year, week } = isoWeekOf(now);
  return weekKey(year, week);
}

/** Monday of a week key such as 2026-W48, as a UTC date. */
export function mondayOf(key: string): Date {
  const [y = 1970, w = 1] = key.split("-W").map(Number);
  const jan4 = new Date(Date.UTC(y, 0, 4)); // always in week 1
  const week1Monday = jan4.getTime() - ((jan4.getUTCDay() || 7) - 1) * DAY_MS;
  return new Date(week1Monday + (w - 1) * 7 * DAY_MS);
}

export function shiftWeek(key: string, delta: number): string {
  const { year, week } = isoWeekOf(new Date(mondayOf(key).getTime() + delta * 7 * DAY_MS));
  return weekKey(year, week);
}

const shortDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const longDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const weekdayName = new Intl.DateTimeFormat("en-GB", { weekday: "long", timeZone: "UTC" });
const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "UTC" });

/** "23 – 29 Nov 2026" for a week key. */
export function weekLabel(key: string): string {
  const monday = mondayOf(key);
  const sunday = new Date(monday.getTime() + 6 * DAY_MS);
  const sameMonth = monday.getUTCMonth() === sunday.getUTCMonth();
  const from = sameMonth ? String(monday.getUTCDate()) : shortDate.format(monday);
  return `${from} – ${longDate.format(sunday)}`;
}

export const dayName = (iso: string) => weekdayName.format(new Date(`${iso}T00:00:00Z`));
export const dayShort = (iso: string) => shortDate.format(new Date(`${iso}T00:00:00Z`));
export const dateLong = (iso: string) => longDate.format(new Date(`${iso}T00:00:00Z`));
/** Times are recorded and shown on the server's UTC clock. */
export const clockTime = (iso: string) => clock.format(new Date(iso));

/** 564 -> "9 h 24 min"; 0 -> "0 h". */
export function formatMinutes(total: number): string {
  const sign = total < 0 ? "-" : "";
  const m = Math.abs(Math.round(total));
  const h = Math.floor(m / 60);
  const rest = m % 60;
  if (h === 0) return `${sign}${rest} min`;
  return rest === 0 ? `${sign}${h} h` : `${sign}${h} h ${rest} min`;
}

/** "3.0" or "2.5" days from the API's decimal strings. */
export const formatDays = (v: string | number) => {
  const n = Number(v);
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
};

export const SIGNED_DAYS = (v: string | number) => {
  const n = Number(v);
  return `${n > 0 ? "+" : n < 0 ? "−" : ""}${formatDays(Math.abs(n))}`;
};

export const TIMESHEET_STATUS: Record<string, { label: string; tone: Tone }> = {
  none: { label: "Nothing recorded", tone: "neutral" },
  draft: { label: "Draft", tone: "neutral" },
  submitted: { label: "Waiting for approval", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Sent back", tone: "danger" },
};

export const FLEX_STATUS: Record<string, { label: string; tone: Tone }> = {
  requested: { label: "Waiting for a decision", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Not approved", tone: "danger" },
  ended: { label: "Ended", tone: "neutral" },
};

export const FLEX_KIND: Record<string, string> = {
  remote_days: "Remote days",
  compressed_week: "Compressed week",
  reduced_hours: "Reduced hours",
};

export const ABSENCE_KIND: Record<string, string> = {
  sick: "Sick",
  unpaid: "Unpaid",
  unexcused: "Unexcused",
  leave: "Leave",
  absent: "Absent",
};

export const LEAVE_TYPE: Record<string, string> = {
  annual: "Annual leave",
  sick: "Sick leave",
  personal: "Personal leave",
};

export const LEDGER_SOURCE: Record<string, string> = {
  workflow: "Approved leave request",
  absence: "Recorded absence",
  adjustment: "HR adjustment",
  entitlement: "Yearly entitlement",
};

export const WEEKDAYS = [
  { value: "MON", label: "Mon" },
  { value: "TUE", label: "Tue" },
  { value: "WED", label: "Wed" },
  { value: "THU", label: "Thu" },
  { value: "FRI", label: "Fri" },
  { value: "SAT", label: "Sat" },
  { value: "SUN", label: "Sun" },
] as const;
