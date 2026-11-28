import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { ApiError } from "@/services/api";
import { essApi, type EssBankChange } from "@/services/hr/ess";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { FormMessage, TOUCH, day, errorText, stagger } from "./shared";

const STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "Waiting for HR", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Not approved", tone: "danger" },
};

const schema = z.object({
  iban: z.string().trim().min(15, "Enter the full IBAN, for example TR33 0006 1005 1978 6457 8413 26."),
  holder_name: z.string().trim().min(2, "Enter the name on the account.").max(160, "Use 160 characters or fewer."),
});
type Values = z.infer<typeof schema>;

/** Which form field a server code belongs to. The server never echoes the IBAN. */
const CODE_FIELD: Record<string, keyof Values> = { iban_invalid: "iban", holder_mismatch: "holder_name" };

function ChangeDialog({ holder, onClose }: { holder: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { iban: "", holder_name: holder },
  });
  const send = useMutation({
    mutationFn: (v: Values) => essApi.requestBankChange(v),
    onSuccess: async () => {
      toast({ tone: "success", title: "Change sent to HR", body: "Payroll keeps the old account until HR approves it." });
      await qc.invalidateQueries({ queryKey: ["ess"] });
      onClose();
    },
    onError: (e) => {
      const field = e instanceof ApiError ? CODE_FIELD[e.code] : undefined;
      setError(field ?? "root", { message: errorText(e) });
    },
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && !send.isPending && onClose()}
      title="Change bank account"
      description="HR checks the change before payroll uses it."
      footer={
        <>
          <Button type="button" variant="secondary" className="min-h-[44px] sm:min-h-9" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="bank-change" loading={send.isPending} className="min-h-[44px] sm:min-h-9">Send to HR</Button>
        </>
      }
    >
      <form id="bank-change" noValidate onSubmit={handleSubmit((v) => send.mutate(v))} className={`flex flex-col gap-4 ${TOUCH}`}>
        <TextField label="IBAN" autoComplete="off" spellCheck={false} placeholder="TR00 0000 0000 0000 0000 0000 00" error={errors.iban?.message} {...register("iban")} />
        <TextField label="Name on the account" autoComplete="off" hint="It must match your name." error={errors.holder_name?.message} {...register("holder_name")} />
        <p className="t-small text-muted">
          For your safety PeopleOS shows only the last four characters of an IBAN after you send it. HR sees the same masked number.
        </p>
        {errors.root?.message && <FormMessage>{errors.root.message}</FormMessage>}
      </form>
    </Dialog>
  );
}

function ChangeRow({ c, i }: { c: EssBankChange; i: number }) {
  const s = STATUS[c.status] ?? { label: c.status, tone: "neutral" as Tone };
  return (
    <li className="enter flex flex-col gap-1 py-3 sm:flex-row sm:items-start sm:justify-between" style={stagger(i)}>
      <div className="min-w-0">
        <p className="t-body tabular break-all">{c.iban_masked}</p>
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

export function BankAccount({ holder }: { holder: string }) {
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ["ess", "bank"], queryFn: essApi.bankAccount, retry: false });
  if (q.isPending) {
    return (
      <div aria-busy="true" aria-label="Loading your bank account">
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const b = q.data;
  return (
    <div className="flex flex-col gap-4">
      {b.has_account ? (
        <dl className="flex flex-col gap-3">
          <div>
            <dt className="t-small text-muted">IBAN</dt>
            <dd className="t-body tabular break-all">{b.iban_masked}</dd>
          </div>
          <div>
            <dt className="t-small text-muted">Name on the account</dt>
            <dd className="t-body">{b.holder_name}</dd>
          </div>
          <div>
            <dt className="t-small text-muted">Last changed</dt>
            <dd className="t-body">{day(b.updated_at)}</dd>
          </div>
        </dl>
      ) : (
        <p className="t-body text-muted">No bank account on file yet. Ask HR to add one so payroll can pay you.</p>
      )}
      {b.pending_change && (
        <p role="status" className="enter rounded-md border border-line bg-warning-soft px-3 py-2 t-small text-warning">
          Waiting for HR: {b.pending_change.iban_masked}. Payroll still uses the account above.
        </p>
      )}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <Button variant="secondary" disabled={b.pending_change !== null} className="min-h-[44px] max-sm:w-full sm:min-h-9" onClick={() => setOpen(true)}>
          Change bank account
        </Button>
        {b.pending_change && <span className="t-small text-muted">One change at a time. You can ask again after HR answers.</span>}
      </div>
      {b.changes.length > 0 && (
        <div>
          <h3 className="t-body font-[560]">Earlier requests</h3>
          <ul className="divide-y divide-line">
            {b.changes.map((c, i) => (
              <ChangeRow key={c.id} c={c} i={i} />
            ))}
          </ul>
        </div>
      )}
      {open && <ChangeDialog holder={holder} onClose={() => setOpen(false)} />}
    </div>
  );
}
