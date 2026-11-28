/** Dates, labels and small helpers shared by the employee file and the hire form. */

/** "3 Mar 2026". Date-only strings are calendar days, so they are read as UTC to avoid a one-day shift. */
export const day = (v?: string | null): string => {
  if (!v) return "—";
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: v.length === 10 ? "UTC" : undefined });
};

/** Today as YYYY-MM-DD in the viewer's time zone (what a date input expects). */
export const today = (): string => {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
};

export const sizeLabel = (bytes: number): string =>
  bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

export const label = (map: Record<string, string>, key: string | null | undefined): string => (key ? (map[key] ?? key) : "—");

export const options = (map: Record<string, string>) => Object.entries(map).map(([value, text]) => ({ value, label: text }));

export const EMPLOYMENT_TYPE: Record<string, string> = { full_time: "Full time", part_time: "Part time", contractor: "Contractor" };
export const CONTRACT_TYPE: Record<string, string> = { permanent: "Permanent", fixed_term: "Fixed term", internship: "Internship" };
export const CHANGE_TYPE: Record<string, string> = {
  hire: "Hired",
  promotion: "Promoted",
  transfer: "Moved department",
  title_change: "Changed title",
  manager_change: "New manager",
  termination: "Left",
};
export const TERMINATION_REASON: Record<string, string> = {
  resignation: "Resignation",
  retirement: "Retirement",
  end_of_contract: "End of contract",
  dismissal: "Dismissal",
  redundancy: "Redundancy",
};
export const QUALIFICATION_KIND: Record<string, string> = { degree: "Degree", certificate: "Certificate", language: "Language", licence: "Licence" };
export const DOCUMENT_CATEGORY: Record<string, string> = {
  contract: "Contract",
  id_copy: "ID copy",
  certificate: "Certificate",
  payslip: "Payslip",
  other: "Other",
};
export const DOCUMENT_VISIBILITY: Record<string, string> = { employee: "Employee can see", hr_only: "HR only" };

export const PHONE_PATTERN = /^\+?[0-9][0-9 ()-]{4,30}$/;
export const PHONE_MESSAGE = "Enter a phone number like +90 532 555 0101.";
export const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
