import { ApiError } from "@/services/api";
import { toProblem, type FormProblem } from "../problem";

/**
 * Money arrives as a Decimal string ("1200000.00"). Nothing here turns it into a float: the
 * difference between two pay records is computed in whole hundredths with BigInt, then written
 * back as a decimal string for the display formatter.
 */
const hundredths = (v: string): bigint | null => {
  const m = /^(-?)(\d+)(?:\.(\d*))?$/.exec(v.trim());
  if (!m) return null;
  const cents = BigInt(m[2] + ((m[3] ?? "") + "00").slice(0, 2));
  return m[1] ? -cents : cents;
};

/** `a - b` as a plain decimal string with two places ("-1200.50"), or null when either is not a decimal. */
export function decimalDifference(a: string, b: string): string | null {
  const x = hundredths(a);
  const y = hundredths(b);
  if (x === null || y === null) return null;
  const d = x - y;
  const abs = d < 0n ? -d : d;
  const s = abs.toString().padStart(3, "0");
  return `${d < 0n ? "-" : ""}${s.slice(0, -2)}.${s.slice(-2)}`;
}

/** What the user was doing: it decides how a locked month is explained. */
export type PayAction = "add" | "change" | "remove";

const LOCKED: Record<PayAction, string> = {
  add: "That month's payroll run is already approved and locked. Choose a month that is still open.",
  change: "This change reaches a month whose payroll run is already approved and locked. Choose a later effective date.",
  remove: "The payroll run that used this entry is already approved and locked, so it can't be removed.",
};
const DUPLICATE = "This entry was already recorded. Check the list before adding it again.";

export const SELF_CHANGE_MESSAGE =
  "You can't change this pay record. Nobody can change their own pay, and it takes payroll management access.";

/**
 * A failed pay write as a form problem: 409 (a locked month, a repeated entry) and 403 get their
 * own sentences, the rest is the generic one. `run_locked` is what adding says for an approved
 * month, `period_locked` what changing and removing say.
 */
export function payProblem(e: unknown, action: PayAction = "add"): FormProblem {
  if (e instanceof ApiError) {
    if (e.status === 409 && (e.code === "run_locked" || e.code === "period_locked")) return { message: LOCKED[action] };
    if (e.status === 409 && e.code === "duplicate") return { message: DUPLICATE };
    if (e.status === 403) return { message: SELF_CHANGE_MESSAGE };
  }
  return toProblem(e);
}
