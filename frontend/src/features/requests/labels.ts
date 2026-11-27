import type { Tone } from "@/components/ui/StatusPill";

export const STATE_LABEL: Record<string, string> = {
  draft: "Draft",
  submitted: "Submitted",
  pending_approval: "Waiting for approval",
  approved: "Approved",
  rejected: "Not approved",
  in_progress: "In progress",
  completed: "Completed",
  cancelled: "Cancelled",
};

export const STATE_TONE: Record<string, Tone> = {
  draft: "neutral",
  submitted: "info",
  pending_approval: "warning",
  approved: "success",
  rejected: "danger",
  in_progress: "info",
  completed: "success",
  cancelled: "neutral",
};

export const ACTION_LABEL: Record<string, string> = {
  submit: "Submitted",
  route: "Sent for approval",
  approve: "Approved",
  reject: "Rejected",
  cancel: "Cancelled",
  start: "Follow-up started",
  complete: "Completed",
};

export const TASK_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "Waiting", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
  completed: { label: "Done", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const ASSIGNEE_LABEL: Record<string, string> = {
  manager: "Requester's line manager",
  hr: "People team (HR specialists and administrators)",
  hr_admin: "HR administrators",
};

const dateFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const formatDate = (iso: string) => dateFmt.format(new Date(iso));
export const formatDateTime = (iso: string) => dateTimeFmt.format(new Date(iso));

export function relative(iso: string, now = Date.now()): string {
  const mins = Math.round((now - new Date(iso).getTime()) / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

export function formatFieldValue(type: string, value: unknown, options?: string[] | null): string {
  if (value === undefined || value === null || value === "") return "Not given";
  if (type === "date") return dateFmt.format(new Date(`${String(value)}T00:00:00`));
  if (type === "select" && options && !options.includes(String(value))) return String(value);
  const s = String(value);
  return type === "select" ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

/** Router state a list sends with the link to a request, so the back link returns to that list. */
export const DETAIL_ORIGIN = {
  approvals: { to: "/approvals", label: "Approvals" },
  requests: { to: "/requests", label: "My requests" },
} as const;
export type DetailOrigin = keyof typeof DETAIL_ORIGIN;
