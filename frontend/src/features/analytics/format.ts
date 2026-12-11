/** Number and month formatting shared by every analytics screen, so a table and a chart show the same text. */

export const CURRENCY = "TRY"; // the seeded currency (MODULE3_PLAN.md 3.5)
export const HIDDEN_TEXT = "Hidden: fewer than 5 people";

const int = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const one = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const two = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });

export const fmtInt = (n: number) => int.format(n);
export const fmtOne = (n: number) => one.format(n);
export const fmtMoney = (n: number) => `${CURRENCY} ${int.format(n)}`;
export const fmtPct = (n: number) => `${one.format(n)}%`;

/** A probability from the API (0 to 1) as a percentage. */
export const fmtProb = (p: number) => fmtPct(p * 100);

export const signed = (n: number, text: string) => (n > 0 ? `+${text}` : n < 0 ? `−${text.replace(/^-/, "")}` : text);

/** The value of an indicator in its own unit (the API names the unit; it never sends a formatted string). */
export function fmtValue(n: number, unit: string): string {
  switch (unit) {
    case "percent": return fmtPct(n);
    case "fte": return one.format(n);
    case "days": return `${one.format(n)} days`;
    case "currency": return fmtMoney(n);
    case "rating": return `${two.format(n)} of 5`;
    default: return int.format(n); // people, count
  }
}

/** An amount HR entered, in its own unit: "54,321.50 TRY". Always two decimals, as the API sends them. */
export const fmtAmount = (n: number, unit: string) => `${two.format(n)} ${unit}`;

/** Output per FTE in the unit HR entered: "54,321.50 TRY per FTE". */
export const fmtOutput = (n: number, unit: string) => `${fmtAmount(n, unit)} per FTE`;

/** A change in output per FTE against last year, with its sign. */
export const fmtOutputChange = (n: number, unit: string) => signed(n, `${two.format(Math.abs(n))} ${unit}`);

/** A change against the same month last year, with its sign. Percent changes are percentage points. */
export function fmtChange(n: number, unit: string): string {
  const abs = Math.abs(n);
  switch (unit) {
    case "percent": return signed(n, `${one.format(abs)} points`);
    case "fte": return signed(n, one.format(abs));
    case "days": return signed(n, `${one.format(abs)} days`);
    case "currency": return signed(n, fmtMoney(abs));
    case "rating": return signed(n, two.format(abs));
    default: return signed(n, int.format(abs));
  }
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** "2026-10" to "Oct 26" (chart axes) or "October 2026". Anything else is returned as it came. */
export function monthLabel(ym: string, long = false): string {
  const m = /^(\d{4})-(\d{2})/.exec(ym);
  if (!m) return ym;
  const i = Number(m[2]) - 1;
  if (i < 0 || i > 11) return ym;
  return long ? `${LONG[i]} ${m[1]}` : `${MONTHS[i]} ${m[1]!.slice(2)}`;
}

/** The last `count` calendar months, newest first, as YYYY-MM. Used only for the month filter. */
export function recentMonths(count: number, now = new Date()): string[] {
  const out: string[] = [];
  let y = now.getFullYear();
  let m = now.getMonth();
  for (let i = 0; i < count; i++) {
    out.push(`${y}-${String(m + 1).padStart(2, "0")}`);
    m -= 1;
    if (m < 0) { m = 11; y -= 1; }
  }
  return out;
}

export const BAND_LABEL: Record<string, string> = { low: "Low", medium: "Medium", high: "High" };
