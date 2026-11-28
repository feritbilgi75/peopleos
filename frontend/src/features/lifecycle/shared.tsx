import { useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import type { CaseKind, CaseStatus, DocumentStatus, LifecycleDocument, LifecycleTask } from "@/services/talent/lifecycle";

export const KEY = ["lifecycle"] as const;

/** Server message for a failed action, or a plain fallback. */
export const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

/** Dates arrive as ISO strings; show them without a time zone shift. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

export const KIND_LABEL: Record<CaseKind, string> = { onboarding: "Joiner", offboarding: "Leaver" };
export const DATE_LABEL: Record<CaseKind, string> = { onboarding: "Starts", offboarding: "Last day" };

export const EXIT_REASON_LABEL: Record<string, string> = {
  resignation: "Resignation",
  retirement: "Retirement",
  end_of_contract: "End of contract",
  dismissal: "Dismissal",
  redundancy: "Redundancy",
};

export const CATEGORY_LABEL: Record<string, string> = {
  task: "Task",
  document: "Document",
  access_grant: "Give access",
  access_revoke: "Remove access",
};

export const OWNER_LABEL: Record<string, string> = {
  hr: "HR team",
  manager: "Line manager",
  self: "The person",
  department: "A department",
};

export const DOCUMENT_LABEL: Record<string, string> = {
  id_copy: "ID copy",
  signed_contract: "Signed contract",
  bank_details: "Bank details",
  tax_form: "Tax form",
  diploma: "Diploma",
  equipment_return_form: "Equipment return form",
  exit_interview_form: "Exit interview form",
  confidentiality_agreement: "Confidentiality agreement",
};

const caseStatus: Record<CaseStatus, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "neutral" },
  pending_approval: { label: "Waiting for approval", tone: "warning" },
  active: { label: "In progress", tone: "info" },
  completed: { label: "Completed", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" },
  rejected: { label: "Rejected", tone: "danger" },
};

export function CaseStatusPill({ status }: { status: string }) {
  const s = caseStatus[status as CaseStatus] ?? { label: status, tone: "neutral" as Tone };
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

/** Overdue wins over the plain status so late work is never missed. The pill always says it in words. */
export function TaskStatusPill({ task }: { task: Pick<LifecycleTask, "status" | "overdue"> }) {
  if (task.status === "done") return <StatusPill tone="success">Done</StatusPill>;
  if (task.status === "skipped") return <StatusPill tone="neutral">Skipped</StatusPill>;
  if (task.status === "blocked") return <StatusPill tone="danger">Blocked</StatusPill>;
  if (task.overdue) return <StatusPill tone="danger">Overdue</StatusPill>;
  return <StatusPill tone="info">To do</StatusPill>;
}

const documentStatus: Record<DocumentStatus, { label: string; tone: Tone }> = {
  missing: { label: "Missing", tone: "warning" },
  received: { label: "Received", tone: "info" },
  verified: { label: "Verified", tone: "success" },
  waived: { label: "Waived", tone: "neutral" },
};

export function DocumentStatusPill({ status }: { status: LifecycleDocument["status"] }) {
  const s = documentStatus[status as DocumentStatus] ?? { label: status, tone: "neutral" as Tone };
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

export const documentOptions = (Object.keys(documentStatus) as DocumentStatus[]).map((v) => ({ value: v, label: documentStatus[v].label }));

/** An inline message under a form when the server refuses the action. */
export function FormMessage({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="enter rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">
      {children}
    </p>
  );
}

/** "7 of 12 done" in words, with a short bar beside it. The bar alone would say nothing. */
export function Progress({ done, total, text }: { done: number; total: number; text: string }) {
  const pct = total ? Math.round((done / total) * 100) : 0;
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className="h-1.5 w-16 overflow-hidden rounded-sm bg-line">
        <span className="block h-full rounded-sm bg-ink" style={{ width: `${pct}%` }} />
      </span>
      <span className="t-small tabular whitespace-nowrap text-muted">{text}</span>
    </span>
  );
}

/** Refresh every lifecycle view after a change. */
export function useRefresh() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: KEY });
}

/** Find a person by name, then choose them from a list. */
export function PersonPicker({
  value,
  onChange,
  label = "Person",
}: {
  value: number | null;
  onChange: (id: number | null) => void;
  label?: string;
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
      <TextField
        label={`Find ${label.toLowerCase()}`}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Type a name or job title"
        autoComplete="off"
      />
      <SelectField
        label={label}
        value={value === null ? "" : String(value)}
        onChange={(e) => {
          const picked = options.find((o) => o.value === e.target.value) ?? null;
          setChosen(picked);
          onChange(picked ? Number(picked.value) : null);
        }}
        placeholder={found.isPending ? "Loading people…" : items.length === 0 ? "No one matches" : "Choose a person"}
        options={options}
        disabled={found.isPending && options.length === 0}
      />
    </div>
  );
}

/** A dialog that asks for one short note, for example why a task is blocked. */
export function NoteDialog({
  open,
  onOpenChange,
  title,
  description,
  label,
  hint,
  confirmLabel,
  minLength = 1,
  busy,
  error,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  label: string;
  hint?: string;
  confirmLabel: string;
  minLength?: number;
  busy?: boolean;
  error?: string | null;
  onSubmit: (note: string) => void;
}) {
  const [note, setNote] = useState("");
  const ready = note.trim().length >= minLength;
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button loading={busy} disabled={!ready} onClick={() => onSubmit(note.trim())}>{confirmLabel}</Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <TextAreaField label={label} hint={hint} rows={4} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        {error && <FormMessage>{error}</FormMessage>}
      </div>
    </Dialog>
  );
}
