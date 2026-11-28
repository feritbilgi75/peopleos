import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/services/api";
import { SelectField } from "@/components/ui/Fields";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { learningApi, type Certification, type Enrolment } from "@/services/talent/learning";
import { cn } from "@/lib/cn";

export const KEY = ["learning"] as const;

/** Server message for a failed action, or a plain fallback. */
export const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

export const LEVELS = [1, 2, 3, 4, 5] as const;
export const LEVEL_NAME: Record<number, string> = { 1: "Aware", 2: "Basic", 3: "Working", 4: "Advanced", 5: "Expert" };
export const levelOptions = LEVELS.map((n) => ({ value: String(n), label: `${n}: ${LEVEL_NAME[n]}` }));

export const DELIVERY: Record<string, string> = {
  online: "Online",
  classroom: "Classroom",
  blended: "Blended",
  self_paced: "Self-paced",
};

/** Dates arrive as ISO strings; show them in the reader's language without a time zone shift. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

/** An inline message under a form when the server refuses the action. */
export function FormMessage({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="enter rounded-md border border-line bg-danger-soft px-3 py-2 t-small text-danger">
      {children}
    </p>
  );
}

/**
 * Five steps with the number beside them: a bar alone says nothing (DESIGN_SYSTEM).
 * Filled steps are the level you have; outlined steps up to `required` are the gap.
 */
export function LevelMeter({ value, required, label }: { value: number | null; required?: number; label: string }) {
  const have = value ?? 0;
  return (
    <span className="inline-flex items-center gap-2">
      <span role="img" aria-label={label} className="inline-flex gap-0.5">
        {LEVELS.map((n) => (
          <span
            key={n}
            aria-hidden
            className={cn(
              "h-2 w-5 rounded-sm",
              n <= have ? "bg-ink" : required !== undefined && n <= required ? "bg-warning-soft ring-1 ring-inset ring-warning" : "bg-line",
            )}
          />
        ))}
      </span>
      <span className="t-small tabular text-muted">{value === null ? "No level" : `${value} of 5`}</span>
    </span>
  );
}

const enrolmentStatus = (e: Pick<Enrolment, "status" | "outcome">): { label: string; tone: Tone } => {
  if (e.status === "completed") return e.outcome === "pass" ? { label: "Passed", tone: "success" } : { label: "Not passed", tone: "danger" };
  if (e.status === "withdrawn") return { label: "Withdrawn", tone: "neutral" };
  return { label: "Enrolled", tone: "info" };
};

export function EnrolmentStatus({ enrolment }: { enrolment: Pick<Enrolment, "status" | "outcome"> }) {
  const s = enrolmentStatus(enrolment);
  return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
}

const certTone: Record<string, Tone> = { valid: "success", expiring: "warning", expired: "danger", revoked: "neutral" };

/** The pill always carries the plain-language status ("Expiring in 25 days"), never colour alone. */
export function CertificationStatus({ cert }: { cert: Pick<Certification, "status" | "status_text"> }) {
  return <StatusPill tone={certTone[cert.status] ?? "neutral"}>{cert.status_text}</StatusPill>;
}

/** Enrol the caller (or `employeeId`) in a course or a program, then refresh every learning view. */
export function useEnrol(employeeId?: number) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: (target: { course_key?: string; program_key?: string }) =>
      learningApi.enrol({ ...target, employee_id: employeeId }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: KEY });
      const names = r.items.map((i) => i.course_title).join(", ");
      toast({ tone: "success", title: r.items.length === 1 ? "Enrolled" : `Enrolled in ${r.items.length} courses`, body: names });
    },
    onError: (e) => toast({ tone: "error", title: "Could not enrol", body: errorText(e) }),
  });
}

/** Find a person by name, then choose them from a list. Used by HR forms. */
export function PersonPicker({ value, onChange, label = "Person" }: { value: number | null; onChange: (id: number | null) => void; label?: string }) {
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
      <TextField label={`Find ${label.toLowerCase()}`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type a name or job title" autoComplete="off" />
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
