import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus } from "lucide-react";
import { hrisApi, type Contract, type ContractInput } from "@/services/hr/hris";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { SelectField } from "@/components/ui/Fields";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { FormDialog } from "../FormDialog";
import { CONTRACT_TYPE, day, label, options } from "../format";
import { useEmployeeMutation, useServerProblem } from "../useEmployeeMutation";
import type { TabContext } from "./types";

const schema = z
  .object({
    contract_type: z.string().refine((v) => v in CONTRACT_TYPE, "Choose a contract type."),
    start_date: z.string().min(1, "Enter a start date."),
    end_date: z.string(),
    weekly_hours: z
      .string()
      .trim()
      .min(1, "Enter the weekly hours.")
      .refine((v) => /^\d{1,2}(\.\d)?$/.test(v) && Number(v) > 0 && Number(v) <= 60, "Enter hours above 0 and up to 60, like 37.5."),
    probation_end: z.string(),
  })
  .superRefine((v, ctx) => {
    const issue = (path: string, message: string) => ctx.addIssue({ code: "custom", path: [path], message });
    const hasEnd = v.contract_type === "fixed_term" || v.contract_type === "internship";
    if (v.contract_type === "fixed_term" && !v.end_date) issue("end_date", "A fixed-term contract needs an end date.");
    if (hasEnd && v.end_date && v.start_date && v.end_date < v.start_date) issue("end_date", "The end date is before the start date.");
    if (v.probation_end && v.start_date && v.probation_end < v.start_date) issue("probation_end", "The probation end is before the start date.");
    if (v.probation_end && hasEnd && v.end_date && v.probation_end > v.end_date) issue("probation_end", "The probation end is after the contract end.");
  });
type Values = z.infer<typeof schema>;
const FIELDS = Object.keys(schema.shape);

function NewContractDialog({ id, current, onClose }: { id: number; current?: Contract; onClose: () => void }) {
  const { register, control, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      contract_type: "",
      start_date: "",
      end_date: "",
      weekly_hours: current ? String(Number(current.weekly_hours)) : "40",
      probation_end: "",
    },
  });
  const type = useWatch({ control, name: "contract_type" });
  const showEnd = type === "fixed_term" || type === "internship";
  const problems = useServerProblem<Values>(setError, FIELDS);
  const save = useEmployeeMutation(id, (body: ContractInput) => hrisApi.addContract(id, body), {
    success: "Contract added",
    onDone: onClose,
    onProblem: problems.apply,
  });
  const submit = handleSubmit((v) => {
    problems.clear();
    save.mutate({
      contract_type: v.contract_type as ContractInput["contract_type"],
      start_date: v.start_date,
      end_date: showEnd && v.end_date ? v.end_date : undefined,
      weekly_hours: Number(v.weekly_hours),
      probation_end: v.probation_end || undefined,
    });
  });
  return (
    <FormDialog
      formId="new-contract"
      title="New contract"
      submitLabel="Add contract"
      busy={save.isPending}
      onOpenChange={(o) => !o && onClose()}
      onSubmit={submit}
      general={problems.general}
      intro={<p className="t-body text-muted">The new contract ends the current one. It must start after the current one started.</p>}
    >
      <SelectField label="Contract type" placeholder="Choose a type" options={options(CONTRACT_TYPE)} error={errors.contract_type?.message} {...register("contract_type")} />
      <TextField label="Start date" type="date" error={errors.start_date?.message} {...register("start_date")} />
      {showEnd && (
        <TextField label={type === "fixed_term" ? "End date" : "End date (optional)"} type="date" error={errors.end_date?.message} {...register("end_date")} />
      )}
      <TextField label="Weekly hours" inputMode="decimal" autoComplete="off" error={errors.weekly_hours?.message} {...register("weekly_hours")} />
      <TextField label="Probation ends (optional)" type="date" error={errors.probation_end?.message} {...register("probation_end")} />
    </FormDialog>
  );
}

const hours = (c: Contract) => `${Number(c.weekly_hours)} h`;

export function ContractsTab({ id, canEdit }: TabContext) {
  const [adding, setAdding] = useState(false);
  const q = useQuery({ queryKey: ["hris", id, "contracts"], queryFn: () => hrisApi.contracts(id), retry: false });
  const active = q.data?.find((c) => c.status === "active");

  const columns: Column<Contract>[] = [
    {
      key: "type",
      header: "Type",
      cell: (c) => (
        <div className="min-w-0">
          <span className="font-[560]">{label(CONTRACT_TYPE, c.contract_type)}</span>
          <p className="t-small text-muted md:hidden">{hours(c)} a week{c.end_date ? `, until ${day(c.end_date)}` : ""}</p>
        </div>
      ),
    },
    { key: "start", header: "Start", cell: (c) => <span className="tabular">{day(c.start_date)}</span> },
    { key: "end", header: "End", cell: (c) => (c.end_date ? <span className="tabular">{day(c.end_date)}</span> : <span className="text-muted">No end date</span>), hideOnMobile: true },
    { key: "hours", header: "Hours per week", cell: (c) => <span className="tabular">{Number(c.weekly_hours)}</span>, hideOnMobile: true },
    { key: "probation", header: "Probation until", cell: (c) => <span className="tabular">{day(c.probation_end)}</span>, hideOnMobile: true },
    { key: "status", header: "Status", cell: (c) => <StatusPill tone={c.status === "active" ? "success" : "neutral"}>{c.status === "active" ? "Active" : "Ended"}</StatusPill> },
  ];

  return (
    <section aria-label="Contracts">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3">
        <h2 className="t-heading">Contracts</h2>
        {canEdit && (
          <Button variant="secondary" size="sm" onClick={() => setAdding(true)}>
            <Plus aria-hidden className="size-3.5" /> New contract
          </Button>
        )}
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : q.data?.length === 0 ? (
        <EmptyState title="No contracts on file">{canEdit ? "Use New contract to record the first one." : "HR adds contracts to a file when someone is hired."}</EmptyState>
      ) : (
        <DataTable caption="Contracts" columns={columns} rows={q.data} rowKey={(c) => c.id} loading={q.isPending} />
      )}
      {adding && <NewContractDialog id={id} current={active} onClose={() => setAdding(false)} />}
    </section>
  );
}
