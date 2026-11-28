import type { Tone } from "@/components/ui/StatusPill";
import type { EssAlert } from "@/services/hr/ess";
import { day } from "./shared";

export interface AlertView {
  pill: string;
  tone: Tone;
  text: string;
  linkLabel: string;
}

const inDays = (n: number | null) => (n === null ? "" : n === 0 ? " (today)" : n === 1 ? " (tomorrow)" : ` (in ${n} days)`);

/** The words for one server alert. Every alert has a pill with text, so colour is never the only signal. */
export function alertView(a: EssAlert): AlertView {
  switch (a.kind) {
    case "qualification_expired":
      return { pill: "Expired", tone: "danger", text: `${a.subject} expired on ${day(a.due_date)}.`, linkLabel: "Open documents" };
    case "qualification_expiring":
      return { pill: "Expires soon", tone: "warning", text: `${a.subject} expires on ${day(a.due_date)}${inDays(a.days_left)}.`, linkLabel: "Open documents" };
    case "contract_ending":
      return { pill: "Ends soon", tone: "warning", text: `Your fixed-term contract ends on ${day(a.due_date)}${inDays(a.days_left)}.`, linkLabel: "Open My HR" };
    case "probation_ending":
      return { pill: "Probation", tone: "info", text: `Your probation period ends on ${day(a.due_date)}${inDays(a.days_left)}.`, linkLabel: "Open My HR" };
    case "timesheet_rejected":
      return { pill: "Sent back", tone: "warning", text: `Your manager sent back your hours for ${a.subject}. Fix them and send again.`, linkLabel: "Open my time" };
    case "bank_change_pending":
      return { pill: "Waiting for HR", tone: "info", text: "Your bank account change is waiting for HR. Payroll still uses the old account.", linkLabel: "Open profile" };
    case "bank_change_rejected":
      return { pill: "Not approved", tone: "warning", text: "HR did not approve your last bank account change. Check the note and ask again.", linkLabel: "Open profile" };
    default:
      return { pill: "Notice", tone: "neutral", text: a.subject, linkLabel: "Open" };
  }
}

export const OPEN_ITEM_LABEL: Record<string, { label: string; status: string; tone: Tone }> = {
  bank_change: { label: "Bank account change", status: "Waiting for HR", tone: "warning" },
  flex_request: { label: "Flexible work request", status: "Waiting for your manager", tone: "warning" },
  timesheet: { label: "Weekly hours", status: "Waiting for your manager", tone: "warning" },
};
