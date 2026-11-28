import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { PERIOD_PATTERN, formatPeriod } from "@/features/payroll/shared";
import { payrollApi, type PayChange, type DeductionInput } from "@/services/hr/payroll";
import { FormDialog } from "../FormDialog";
import { today } from "../format";
import { useServerProblem } from "../useEmployeeMutation";
import { payProblem, type PayAction } from "./payWrites";

export const PAY_HISTORY_KEY = (employeeId: number) => ["payroll", "pay-history", employeeId] as const;

/** Whole units or two decimals, above zero, at most ten digits before the point (the server's limit). */
const AMOUNT = /^\d{1,10}(\.\d{1,2})?$/;
const amount = (what: string) =>
  z.string().trim().refine((v) => AMOUNT.test(v) && /[1-9]/.test(v), `Enter ${what} above zero, like 52000 or 52000.50.`);
const period = (what: string) => z.string().trim().regex(PERIOD_PATTERN, `Write ${what} as YYYY-MM, for example 2026-12.`);
const thisMonth = () => today().slice(0, 7);

/**
 * One pay write. On success the pay record and the current salary are fetched again and a toast
 * says what happened; a failure goes through `payProblem` so a locked month or a refusal is
 * explained in the dialog instead of staying a bare status.
 */
function usePayWrite<V>(
  employeeId: number,
  run: (v: V) => Promise<unknown>,
  { success, body, action = "add", onDone, onProblem }: { success: string; body: string; action?: PayAction; onDone: () => void; onProblem: (p: ReturnType<typeof payProblem>) => void },
) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: run,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PAY_HISTORY_KEY(employeeId) });
      qc.invalidateQueries({ queryKey: ["compensation", employeeId] });
      toast({ tone: "success", title: success, body });
      onDone();
    },
    onError: (e) => {
      // The list may be out of date (the entry is gone, or its month was locked meanwhile).
      if (action === "remove") qc.invalidateQueries({ queryKey: PAY_HISTORY_KEY(employeeId) });
      onProblem(payProblem(e, action));
    },
  });
}

const changeSchema = z.object({
  effective_from: z.string().min(1, "Enter the date the new pay starts."),
  annual_base: amount("a yearly base salary"),
  pay_grade: z.string().trim().min(1, "Enter a pay grade.").max(8, "Use 8 characters or fewer."),
  bonus_target_pct: z
    .string()
    .trim()
    .refine((v) => /^\d{1,3}(\.\d{1,2})?$/.test(v) && Number(v) <= 100, "Enter a percentage from 0 to 100, like 10 or 12.5."),
  reason: z.string().trim().min(1, "Say why the pay changes.").max(200, "Use 200 characters or fewer."),
});
type ChangeValues = z.infer<typeof changeSchema>;
const CHANGE_FIELDS = Object.keys(changeSchema.shape);

/** Records a new pay row. The latest row, if any, supplies the grade and bonus target to start from. */
export function ChangePayDialog({ employeeId, name, latest, onClose }: { employeeId: number; name: string; latest?: PayChange; onClose: () => void }) {
  const { register, handleSubmit, setError, formState: { errors } } = useForm<ChangeValues>({
    resolver: zodResolver(changeSchema),
    defaultValues: {
      effective_from: today(),
      annual_base: "",
      pay_grade: latest?.pay_grade ?? "",
      bonus_target_pct: latest ? String(Number(latest.bonus_target_pct)) : "0",
      reason: "",
    },
  });
  const problems = useServerProblem<ChangeValues>(setError, CHANGE_FIELDS);
  const save = usePayWrite(employeeId, (v: ChangeValues) => payrollApi.changePay(employeeId, v), {
    success: "Pay changed",
    action: "change",
    body: name,
    onDone: onClose,
    onProblem: problems.apply,
  });
  const submit = handleSubmit((v) => {
    problems.clear();
    save.mutate(v);
  });
  return (
    <FormDialog
      formId="change-pay"
      title="Change pay"
      description={name}
      submitLabel="Save pay change"
      busy={save.isPending}
      onOpenChange={(o) => !o && onClose()}
      onSubmit={submit}
      general={problems.general}
      intro={<p className="t-body text-muted">This adds a record to the pay history. Earlier records stay as they are.</p>}
    >
      <TextField label="Effective from" type="date" error={errors.effective_from?.message} {...register("effective_from")} />
      <TextField label="New annual base salary (TRY)" inputMode="decimal" autoComplete="off" error={errors.annual_base?.message} {...register("annual_base")} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Pay grade" autoComplete="off" maxLength={8} error={errors.pay_grade?.message} {...register("pay_grade")} />
        <TextField label="Bonus target (%)" inputMode="decimal" autoComplete="off" error={errors.bonus_target_pct?.message} {...register("bonus_target_pct")} />
      </div>
      <TextAreaField label="Reason" rows={3} maxLength={200} error={errors.reason?.message} {...register("reason")} />
    </FormDialog>
  );
}

const bonusSchema = z.object({
  period: period("the month"),
  amount: amount("an amount"),
  reason: z.string().trim().min(1, "Say what the bonus is for.").max(200, "Use 200 characters or fewer."),
});
type BonusValues = z.infer<typeof bonusSchema>;
const BONUS_FIELDS = Object.keys(bonusSchema.shape);

/** A one-off bonus paid in the pay run of one month. */
export function AddBonusDialog({ employeeId, name, onClose }: { employeeId: number; name: string; onClose: () => void }) {
  const { register, handleSubmit, setError, formState: { errors } } = useForm<BonusValues>({
    resolver: zodResolver(bonusSchema),
    defaultValues: { period: thisMonth(), amount: "", reason: "" },
  });
  const problems = useServerProblem<BonusValues>(setError, BONUS_FIELDS);
  const save = usePayWrite(employeeId, (v: BonusValues) => payrollApi.addBonus({ employee_id: employeeId, ...v }), {
    success: "Bonus added",
    body: name,
    onDone: onClose,
    onProblem: problems.apply,
  });
  const submit = handleSubmit((v) => {
    problems.clear();
    save.mutate(v);
  });
  return (
    <FormDialog
      formId="add-bonus"
      title="Add bonus"
      description={name}
      submitLabel="Add bonus"
      busy={save.isPending}
      onOpenChange={(o) => !o && onClose()}
      onSubmit={submit}
      general={problems.general}
    >
      <TextField label="Paid in" hint="Year and month as YYYY-MM" inputMode="numeric" maxLength={7} autoComplete="off" error={errors.period?.message} {...register("period")} />
      <TextField label="Amount (TRY)" inputMode="decimal" autoComplete="off" error={errors.amount?.message} {...register("amount")} />
      <TextAreaField label="Reason" rows={3} maxLength={200} error={errors.reason?.message} {...register("reason")} />
    </FormDialog>
  );
}

export const DEDUCTION_KIND: Record<DeductionInput["kind"], string> = {
  advance: "Salary advance",
  garnishment: "Garnishment",
  union_fee: "Union fee",
  other: "Other",
};

const deductionSchema = z
  .object({
    kind: z.string().refine((v) => v in DEDUCTION_KIND, "Choose a kind of deduction."),
    monthly_amount: amount("a monthly amount"),
    start_period: period("the first month"),
    end_period: z.string().trim(),
  })
  .superRefine((v, ctx) => {
    if (v.end_period && !PERIOD_PATTERN.test(v.end_period)) {
      ctx.addIssue({ code: "custom", path: ["end_period"], message: "Write the last month as YYYY-MM, for example 2027-06." });
    } else if (v.end_period && PERIOD_PATTERN.test(v.start_period) && v.end_period < v.start_period) {
      ctx.addIssue({ code: "custom", path: ["end_period"], message: `The last month is before ${formatPeriod(v.start_period)}.` });
    }
  });
type DeductionValues = z.infer<typeof deductionSchema>;
const DEDUCTION_FIELDS = Object.keys(deductionSchema.shape);

/** A deduction taken from every pay run from the first month on, until the last month if there is one. */
export function AddDeductionDialog({ employeeId, name, onClose }: { employeeId: number; name: string; onClose: () => void }) {
  const { register, handleSubmit, setError, formState: { errors } } = useForm<DeductionValues>({
    resolver: zodResolver(deductionSchema),
    defaultValues: { kind: "", monthly_amount: "", start_period: thisMonth(), end_period: "" },
  });
  const problems = useServerProblem<DeductionValues>(setError, DEDUCTION_FIELDS);
  const save = usePayWrite(
    employeeId,
    (v: DeductionValues) =>
      payrollApi.addDeduction({
        employee_id: employeeId,
        kind: v.kind as DeductionInput["kind"],
        monthly_amount: v.monthly_amount,
        start_period: v.start_period,
        end_period: v.end_period || null,
      }),
    { success: "Deduction added", body: name, onDone: onClose, onProblem: problems.apply },
  );
  const submit = handleSubmit((v) => {
    problems.clear();
    save.mutate(v);
  });
  return (
    <FormDialog
      formId="add-deduction"
      title="Add deduction"
      description={name}
      submitLabel="Add deduction"
      busy={save.isPending}
      onOpenChange={(o) => !o && onClose()}
      onSubmit={submit}
      general={problems.general}
    >
      <SelectField
        label="Kind"
        placeholder="Choose a kind"
        options={Object.entries(DEDUCTION_KIND).map(([value, label]) => ({ value, label }))}
        error={errors.kind?.message}
        {...register("kind")}
      />
      <TextField label="Amount each month (TRY)" inputMode="decimal" autoComplete="off" error={errors.monthly_amount?.message} {...register("monthly_amount")} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="From" hint="YYYY-MM" inputMode="numeric" maxLength={7} autoComplete="off" error={errors.start_period?.message} {...register("start_period")} />
        <TextField label="Until (optional)" hint="YYYY-MM, empty means ongoing" inputMode="numeric" maxLength={7} autoComplete="off" error={errors.end_period?.message} {...register("end_period")} />
      </div>
    </FormDialog>
  );
}

/** What a row to remove is called in the dialog, and which request removes it. */
export type Removal = { kind: "bonus" | "deduction"; id: number; what: string };

/**
 * Removes a bonus or a deduction after a plain confirmation. Nothing is sent until the button is
 * pressed. A month that is already approved is refused by the server, and the sentence says so here.
 */
export function RemoveEntryDialog({ employeeId, name, entry, onClose }: { employeeId: number; name: string; entry: Removal; onClose: () => void }) {
  const [problem, setProblem] = useState<string | null>(null);
  const remove = usePayWrite(
    employeeId,
    () => (entry.kind === "bonus" ? payrollApi.deleteBonus(entry.id) : payrollApi.deleteDeduction(entry.id)),
    {
      success: entry.kind === "bonus" ? "Bonus removed" : "Deduction removed",
      body: name,
      action: "remove",
      onDone: onClose,
      onProblem: (p) => setProblem(p.message),
    },
  );
  return (
    <FormDialog
      formId="remove-pay-entry"
      title={`Remove this ${entry.kind}?`}
      description={name}
      submitLabel={`Remove ${entry.kind}`}
      danger
      busy={remove.isPending}
      onOpenChange={(o) => !o && onClose()}
      onSubmit={(e) => {
        e.preventDefault();
        setProblem(null);
        remove.mutate(undefined);
      }}
      general={problem}
    >
      <p className="t-body">{entry.what.charAt(0).toUpperCase() + entry.what.slice(1)}.</p>
      <p className="t-small text-muted">It leaves the pay history and no later pay run will use it. This can&apos;t be undone.</p>
    </FormDialog>
  );
}
