import { useQuery } from "@tanstack/react-query";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "@/services/api";
import { hrisApi, type EmployeeFile, type EmployeePatch, type TerminateInput } from "@/services/hr/hris";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { TextField } from "@/components/ui/TextField";
import { FormDialog } from "../FormDialog";
import { ManagerPicker, type PickedPerson } from "../ManagerPicker";
import { EMPLOYMENT_TYPE, TERMINATION_REASON, options, today } from "../format";
import { useEmployeeMutation, useServerProblem } from "../useEmployeeMutation";

const noteSchema = z.string().trim().max(500, "Use 500 characters or fewer.");
const dateNotInFuture = (what: string) => z.string().refine((v) => v === "" || v <= today(), `${what} can't be in the future.`);

const jobSchema = z.object({
  job_title: z.string().trim().min(2, "Enter a job title of at least 2 characters.").max(120, "Use 120 characters or fewer."),
  department_id: z.string().min(1, "Choose a department."),
  manager: z.object({ id: z.number(), label: z.string(), detail: z.string().optional() }).nullable(),
  location: z.string().trim().min(1, "Enter a location.").max(80, "Use 80 characters or fewer."),
  employment_type: z.string().refine((v) => v in EMPLOYMENT_TYPE, "Choose an employment type."),
  is_promotion: z.boolean(),
  effective_date: dateNotInFuture("The effective date"),
  note: noteSchema,
});
type JobValues = z.infer<typeof jobSchema>;
const JOB_FIELDS = Object.keys(jobSchema.shape);

/** Changes job data. Only fields that differ are sent; each change leaves a job history row. */
export function EditJobDialog({ id, file, manager, onClose }: { id: number; file: EmployeeFile; manager: PickedPerson | null; onClose: () => void }) {
  const departments = useQuery({ queryKey: ["departments"], queryFn: api.departments, staleTime: 10 * 60_000 });
  const { register, control, handleSubmit, setError, formState: { errors } } = useForm<JobValues>({
    resolver: zodResolver(jobSchema),
    defaultValues: {
      job_title: file.job_title,
      department_id: String(file.department_id),
      manager,
      location: file.location,
      employment_type: file.employment_type ?? "",
      is_promotion: false,
      effective_date: "",
      note: "",
    },
  });
  const problems = useServerProblem<JobValues>(setError, JOB_FIELDS);
  const save = useEmployeeMutation(id, (patch: Partial<EmployeePatch>) => hrisApi.updateEmployee(id, patch), {
    success: "Job saved",
    onDone: onClose,
    onProblem: problems.apply,
    aliases: { manager_id: "manager" },
  });

  const submit = handleSubmit((v) => {
    problems.clear();
    const patch: Partial<EmployeePatch> = {};
    if (v.job_title !== file.job_title) patch.job_title = v.job_title;
    if (Number(v.department_id) !== file.department_id) patch.department_id = Number(v.department_id);
    if ((v.manager?.id ?? null) !== file.manager_id) patch.manager_id = v.manager?.id ?? null;
    if (v.location !== file.location) patch.location = v.location;
    if (v.employment_type && v.employment_type !== file.employment_type) patch.employment_type = v.employment_type as EmployeePatch["employment_type"];
    if (Object.keys(patch).length === 0) return problems.apply({ message: "Change at least one field first." });
    if (v.is_promotion && !patch.job_title) return setError("is_promotion", { type: "client", message: "A promotion needs a new job title." });
    if (v.is_promotion) patch.is_promotion = true;
    if (v.effective_date) patch.effective_date = v.effective_date;
    if (v.note) patch.note = v.note;
    save.mutate(patch);
  });

  return (
    <FormDialog
      formId="edit-job"
      title="Edit job"
      description={`${file.first_name} ${file.last_name}`}
      submitLabel="Save job"
      busy={save.isPending}
      onOpenChange={(o) => !o && onClose()}
      onSubmit={submit}
      general={problems.general}
    >
      <TextField label="Job title" autoComplete="off" error={errors.job_title?.message} {...register("job_title")} />
      <SelectField
        label="Department"
        options={(departments.data ?? [{ id: file.department_id, name: file.department_name, code: "" }]).map((d) => ({ value: String(d.id), label: d.name }))}
        error={errors.department_id?.message}
        {...register("department_id")}
      />
      <Controller
        control={control}
        name="manager"
        render={({ field }) => (
          <ManagerPicker label="Manager" value={field.value} onChange={field.onChange} error={errors.manager?.message} excludeId={id} hint="Remove the manager if the person reports to no one." />
        )}
      />
      <TextField label="Location" autoComplete="off" error={errors.location?.message} {...register("location")} />
      <SelectField label="Employment type" options={options(EMPLOYMENT_TYPE)} error={errors.employment_type?.message} {...register("employment_type")} />
      <div className="flex flex-col gap-1.5">
        <label className="flex items-start gap-2 t-body">
          <input type="checkbox" className="mt-1 size-4 accent-accent" aria-describedby={errors.is_promotion ? "promotion-error" : undefined} {...register("is_promotion")} />
          This is a promotion
        </label>
        {errors.is_promotion && <p id="promotion-error" role="alert" className="t-small text-danger">{errors.is_promotion.message}</p>}
      </div>
      <TextField label="Effective date (optional)" type="date" max={today()} hint="Empty means today." error={errors.effective_date?.message} {...register("effective_date")} />
      <TextAreaField label="Note for the job history (optional)" rows={3} maxLength={500} error={errors.note?.message} {...register("note")} />
    </FormDialog>
  );
}

const terminateSchema = z.object({
  termination_date: z.string().min(1, "Enter the last day of employment.").refine((v) => v <= today(), "The date can't be in the future."),
  reason: z.string().refine((v) => v in TERMINATION_REASON, "Choose a reason."),
  note: noteSchema,
});
type TerminateValues = z.infer<typeof terminateSchema>;
const TERMINATE_FIELDS = Object.keys(terminateSchema.shape);

/** Ends employment. A destructive action, so the consequence is spelled out before the button. */
export function TerminateDialog({ id, file, onClose }: { id: number; file: EmployeeFile; onClose: () => void }) {
  const { register, handleSubmit, setError, formState: { errors } } = useForm<TerminateValues>({
    resolver: zodResolver(terminateSchema),
    defaultValues: { termination_date: "", reason: "", note: "" },
  });
  const problems = useServerProblem<TerminateValues>(setError, TERMINATE_FIELDS);
  const end = useEmployeeMutation(id, (body: TerminateInput) => hrisApi.terminate(id, body), {
    success: "Employment ended",
    onDone: onClose,
    onProblem: problems.apply,
    aliases: { date: "termination_date" },
  });
  const submit = handleSubmit((v) => {
    problems.clear();
    end.mutate({
      termination_date: v.termination_date,
      reason: v.reason as TerminateInput["reason"],
      note: v.note || undefined,
    });
  });

  return (
    <FormDialog
      formId="terminate-employee"
      title="Terminate employment"
      description={`${file.first_name} ${file.last_name}`}
      submitLabel="Terminate employment"
      danger
      busy={end.isPending}
      onOpenChange={(o) => !o && onClose()}
      onSubmit={submit}
      general={problems.general}
      intro={<p className="t-body text-muted">This ends the contract and removes the person from search. The record stays.</p>}
    >
      <TextField label="Last day of employment" type="date" max={today()} error={errors.termination_date?.message} {...register("termination_date")} />
      <SelectField label="Reason" placeholder="Choose a reason" options={options(TERMINATION_REASON)} error={errors.reason?.message} {...register("reason")} />
      <TextAreaField label="Note (optional)" rows={3} maxLength={500} error={errors.note?.message} {...register("note")} />
    </FormDialog>
  );
}
