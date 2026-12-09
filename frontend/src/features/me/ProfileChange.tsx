import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { ApiError } from "@/services/api";
import { essApi, type EssProfileChange } from "@/services/hr/ess";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { FormMessage, TOUCH, day, errorText, stagger } from "./shared";

export const CHANGE_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "Waiting for HR", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Not approved", tone: "danger" },
};

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

const schema = z.object({
  first_name: z.string().trim().max(80, "Use 80 characters or fewer."),
  last_name: z.string().trim().max(80, "Use 80 characters or fewer."),
  work_email: z
    .string()
    .trim()
    .max(254, "Use 254 characters or fewer.")
    .refine((v) => v === "" || EMAIL.test(v), "Enter an address like name@company.example."),
});
type Values = z.infer<typeof schema>;

/** Which form field a server code or field name belongs to. */
const CODE_FIELD: Record<string, keyof Values> = { email_taken: "work_email" };

/** "Aylin Yilmaz" or "ayla@x.example": what a request asks for, in words. */
export function describeChange(c: Pick<EssProfileChange, "first_name" | "last_name" | "work_email">): string {
  const parts: string[] = [];
  if (c.first_name || c.last_name) parts.push(`name ${[c.first_name, c.last_name].filter(Boolean).join(" ")}`);
  if (c.work_email) parts.push(`work email ${c.work_email}`);
  return parts.join(", ");
}

function ChangeDialog({ current, onClose }: { current: Values; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: current,
  });
  const send = useMutation({
    mutationFn: (body: Partial<Values>) => essApi.requestProfileChange(body),
    onSuccess: async () => {
      toast({ tone: "success", title: "Change sent to HR", body: "Your record keeps the current name and email until HR approves it." });
      await qc.invalidateQueries({ queryKey: ["ess"] });
      onClose();
    },
    onError: (e) => {
      const field = e instanceof ApiError ? (CODE_FIELD[e.code] ?? (e.field as keyof Values | undefined)) : undefined;
      setError(field && field in current ? field : "root", { message: errorText(e) });
    },
  });
  /** Sends only the fields that differ from today's values. */
  const submit = (v: Values) => {
    const body: Partial<Values> = {};
    (Object.keys(current) as (keyof Values)[]).forEach((k) => {
      if (v[k] !== "" && v[k] !== current[k]) body[k] = v[k];
    });
    if (Object.keys(body).length === 0) {
      setError("root", { message: "Change at least one of the three fields, then send." });
      return;
    }
    send.mutate(body);
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && !send.isPending && onClose()}
      title="Change name or work email"
      description="HR checks the change before your record is updated."
      footer={
        <>
          <Button type="button" variant="secondary" className="min-h-[44px] sm:min-h-9" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="profile-change" loading={send.isPending} className="min-h-[44px] sm:min-h-9">Send to HR</Button>
        </>
      }
    >
      <form id="profile-change" noValidate onSubmit={handleSubmit(submit)} className={`flex flex-col gap-4 ${TOUCH}`}>
        <TextField label="First name" autoComplete="off" error={errors.first_name?.message} {...register("first_name")} />
        <TextField label="Last name" autoComplete="off" error={errors.last_name?.message} {...register("last_name")} />
        <TextField
          label="Work email"
          type="email"
          autoComplete="off"
          spellCheck={false}
          hint="You keep signing in with your current address. HR updates the sign-in separately."
          error={errors.work_email?.message}
          {...register("work_email")}
        />
        {errors.root?.message && <FormMessage>{errors.root.message}</FormMessage>}
      </form>
    </Dialog>
  );
}

function ChangeRow({ c, i }: { c: EssProfileChange; i: number }) {
  const s = CHANGE_STATUS[c.status] ?? { label: c.status, tone: "neutral" as Tone };
  return (
    <li className="enter flex flex-col gap-1 py-3 sm:flex-row sm:items-start sm:justify-between" style={stagger(i)}>
      <div className="min-w-0">
        <p className="t-body break-words">{describeChange(c)}</p>
        <p className="t-small text-muted">
          Asked {day(c.requested_at)}
          {c.decided_at ? `, answered ${day(c.decided_at)}` : ""}
        </p>
        {c.note && <p className="t-small text-muted">HR wrote: {c.note}</p>}
      </div>
      <StatusPill tone={s.tone}>{s.label}</StatusPill>
    </li>
  );
}

/** Button, waiting notice and history for a name or work email change (FR-ESS-009). */
export function ProfileChange({ current }: { current: Values }) {
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ["ess", "profile-changes"], queryFn: essApi.profileChanges, retry: false });
  const pending = q.data?.pending_change ?? null;
  const earlier = q.data?.changes ?? [];
  return (
    <div className="flex flex-col gap-4">
      {pending && (
        <p role="status" className="enter rounded-md border border-line bg-warning-soft px-3 py-2 t-small text-warning">
          Waiting for HR: {describeChange(pending)}. Your record still shows the details above.
        </p>
      )}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <Button variant="secondary" disabled={pending !== null} className="min-h-[44px] max-sm:w-full sm:min-h-9" onClick={() => setOpen(true)}>
          Change name or work email
        </Button>
        {pending && <span className="t-small text-muted">One change at a time. You can ask again after HR answers.</span>}
      </div>
      {earlier.length > 0 && (
        <div>
          <h3 className="t-body font-[560]">Earlier name and email requests</h3>
          <ul className="divide-y divide-line">
            {earlier.map((c, i) => (
              <ChangeRow key={c.id} c={c} i={i} />
            ))}
          </ul>
        </div>
      )}
      {open && <ChangeDialog current={current} onClose={() => setOpen(false)} />}
    </div>
  );
}
