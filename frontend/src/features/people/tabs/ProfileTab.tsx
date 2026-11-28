import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Lock, Pencil } from "lucide-react";
import { hrisApi, type EmployeeFile, type EmployeePatch } from "@/services/hr/hris";
import { Button } from "@/components/ui/Button";
import { TextField } from "@/components/ui/TextField";
import { Field } from "../Field";
import { FormDialog } from "../FormDialog";
import { EMPLOYMENT_TYPE, PHONE_MESSAGE, PHONE_PATTERN, day, label, today } from "../format";
import { useEmployeeMutation, useServerProblem } from "../useEmployeeMutation";
import type { TabContext } from "./types";

const optionalPhone = z.string().trim().refine((v) => v === "" || PHONE_PATTERN.test(v), PHONE_MESSAGE);

const schema = z.object({
  phone: z.string().trim().min(1, "Enter a phone number.").regex(PHONE_PATTERN, PHONE_MESSAGE),
  home_city: z.string().trim().min(1, "Enter a home city.").max(80, "Use 80 characters or fewer."),
  birth_date: z.string().min(1, "Enter a date of birth.").refine((v) => v <= today(), "The date of birth can't be in the future."),
  emergency_contact_name: z.string().trim().max(120, "Use 120 characters or fewer."),
  emergency_contact_phone: optionalPhone,
});
type Values = z.infer<typeof schema>;
const FIELDS = Object.keys(schema.shape);

function EditPersonalDialog({ id, file, onClose }: { id: number; file: EmployeeFile; onClose: () => void }) {
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      phone: file.phone ?? "",
      home_city: file.home_city ?? "",
      birth_date: file.birth_date ?? "",
      emergency_contact_name: file.emergency_contact_name ?? "",
      emergency_contact_phone: file.emergency_contact_phone ?? "",
    },
  });
  const problems = useServerProblem<Values>(setError, FIELDS);
  const save = useEmployeeMutation(id, (patch: Partial<EmployeePatch>) => hrisApi.updateEmployee(id, patch), {
    success: "Personal details saved",
    onDone: onClose,
    onProblem: problems.apply,
  });

  const submit = handleSubmit((v) => {
    problems.clear();
    const patch: Partial<EmployeePatch> = {};
    if (v.phone !== (file.phone ?? "")) patch.phone = v.phone;
    if (v.home_city !== (file.home_city ?? "")) patch.home_city = v.home_city;
    if (v.birth_date !== (file.birth_date ?? "")) patch.birth_date = v.birth_date;
    if (v.emergency_contact_name !== (file.emergency_contact_name ?? "")) patch.emergency_contact_name = v.emergency_contact_name || null;
    if (v.emergency_contact_phone !== (file.emergency_contact_phone ?? "")) patch.emergency_contact_phone = v.emergency_contact_phone || null;
    if (Object.keys(patch).length === 0) return problems.apply({ message: "Nothing has changed yet." });
    save.mutate(patch);
  });

  return (
    <FormDialog
      formId="edit-personal"
      title="Edit personal details"
      description={`${file.first_name} ${file.last_name}`}
      submitLabel="Save changes"
      busy={save.isPending}
      onOpenChange={(o) => !o && onClose()}
      onSubmit={submit}
      general={problems.general}
    >
      <TextField label="Phone" type="tel" autoComplete="off" error={errors.phone?.message} {...register("phone")} />
      <TextField label="Home city" autoComplete="off" error={errors.home_city?.message} {...register("home_city")} />
      <TextField label="Date of birth" type="date" max={today()} error={errors.birth_date?.message} {...register("birth_date")} />
      <TextField label="Emergency contact name (optional)" autoComplete="off" error={errors.emergency_contact_name?.message} {...register("emergency_contact_name")} />
      <TextField label="Emergency contact phone (optional)" type="tel" autoComplete="off" error={errors.emergency_contact_phone?.message} {...register("emergency_contact_phone")} />
    </FormDialog>
  );
}

export function ProfileTab({ id, file, canEdit }: TabContext) {
  const [editing, setEditing] = useState(false);
  const full = file.view === "full";
  return (
    <section aria-label="Profile">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="t-heading">Profile</h2>
        {canEdit && full && (
          <Button variant="secondary" size="sm" onClick={() => setEditing(true)}>
            <Pencil aria-hidden className="size-3.5" /> Edit personal details
          </Button>
        )}
      </div>
      <dl className="mt-2 divide-y divide-line">
        <Field label="Name" value={`${file.first_name} ${file.last_name}`} />
        <Field label="Work email" value={<a className="text-accent hover:underline" href={`mailto:${file.work_email}`}>{file.work_email}</a>} />
        {full && (
          <>
            <Field label="Phone" value={<span className="tabular">{file.phone ?? "—"}</span>} />
            <Field label="Home city" value={file.home_city ?? "—"} />
            <Field label="Date of birth" value={day(file.birth_date)} />
            <Field
              label="Emergency contact"
              value={
                file.emergency_contact_name || file.emergency_contact_phone ? (
                  <>
                    {file.emergency_contact_name}
                    {file.emergency_contact_phone && <span className="tabular text-muted"> {file.emergency_contact_name ? "· " : ""}{file.emergency_contact_phone}</span>}
                  </>
                ) : (
                  <span className="text-muted">Not given</span>
                )
              }
            />
            <Field label="Employee number" value={<span className="tabular">{file.employee_number ?? "—"}</span>} />
            <Field label="Hire date" value={day(file.hire_date)} />
            <Field label="Employment type" value={label(EMPLOYMENT_TYPE, file.employment_type)} />
          </>
        )}
      </dl>
      {!full && (
        <p className="mt-4 flex gap-2 rounded-md bg-sunken px-3 py-2.5 t-small text-muted">
          <Lock aria-hidden className="mt-0.5 size-3.5 shrink-0" />
          Personal details are visible to this person, their managers and HR.
        </p>
      )}
      {editing && <EditPersonalDialog id={id} file={file} onClose={() => setEditing(false)} />}
    </section>
  );
}
