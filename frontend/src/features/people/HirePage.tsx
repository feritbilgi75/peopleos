import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Controller, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link, useNavigate } from "react-router";
import { ArrowLeft } from "lucide-react";
import { api } from "@/services/api";
import { hrisApi, type HireInput } from "@/services/hr/hris";
import { Button } from "@/components/ui/Button";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { CONTRACT_TYPE, EMAIL_PATTERN, EMPLOYMENT_TYPE, PHONE_MESSAGE, PHONE_PATTERN, options, today } from "./format";
import { ManagerPicker } from "./ManagerPicker";
import { toProblem } from "./problem";

const required = (message: string) => z.string().trim().min(1, message);
const oneOf = (map: Record<string, string>, message: string) => z.string().refine((v) => v in map, message);

const schema = z
  .object({
    first_name: required("Enter a first name.").max(80, "Use 80 characters or fewer."),
    last_name: required("Enter a last name.").max(80, "Use 80 characters or fewer."),
    work_email: required("Enter a work email.").max(254).regex(EMAIL_PATTERN, "Enter a valid email address, like name@corvane.example."),
    birth_date: required("Enter a date of birth.").refine((v) => v <= today(), "The date of birth can't be in the future."),
    phone: required("Enter a phone number.").regex(PHONE_PATTERN, PHONE_MESSAGE),
    home_city: required("Enter a home city.").max(80, "Use 80 characters or fewer."),
    job_title: required("Enter a job title.").min(2, "Use at least 2 characters.").max(120, "Use 120 characters or fewer."),
    department_id: required("Choose a department."),
    manager: z.object({ id: z.number(), label: z.string(), detail: z.string().optional() }).nullable(),
    location: required("Enter a location.").max(80, "Use 80 characters or fewer."),
    employment_type: oneOf(EMPLOYMENT_TYPE, "Choose an employment type."),
    contract_type: oneOf(CONTRACT_TYPE, "Choose a contract type."),
    start_date: required("Enter a start date."),
    end_date: z.string(),
    weekly_hours: z.string().trim(),
    probation_end: z.string(),
  })
  .superRefine((v, ctx) => {
    const issue = (path: string, message: string) => ctx.addIssue({ code: "custom", path: [path], message });
    const hasEnd = v.contract_type === "fixed_term" || v.contract_type === "internship";
    if (v.contract_type === "fixed_term" && !v.end_date) issue("end_date", "A fixed-term contract needs an end date.");
    if (hasEnd && v.end_date && v.start_date && v.end_date < v.start_date) issue("end_date", "The end date is before the start date.");
    if (v.weekly_hours) {
      const n = Number(v.weekly_hours);
      if (!/^\d{1,2}(\.\d)?$/.test(v.weekly_hours) || n <= 0 || n > 60) issue("weekly_hours", "Enter hours above 0 and up to 60, like 37.5.");
    }
    if (v.probation_end && v.start_date && v.probation_end < v.start_date) issue("probation_end", "The probation end is before the start date.");
    if (v.probation_end && hasEnd && v.end_date && v.probation_end > v.end_date) issue("probation_end", "The probation end is after the contract end.");
  });
type Values = z.infer<typeof schema>;
type FieldName = keyof Values;

const FIELD_NAMES = Object.keys(schema.shape) as FieldName[];
/** The server names fields by API name; two of them differ from the form's. */
const ALIASES: Record<string, string> = { manager_id: "manager" };

const empty: Values = {
  first_name: "", last_name: "", work_email: "", birth_date: "", phone: "", home_city: "",
  job_title: "", department_id: "", manager: null, location: "", employment_type: "",
  contract_type: "", start_date: "", end_date: "", weekly_hours: "", probation_end: "",
};

function Section({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="grid gap-5 border-t border-line pt-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-10">
      <div>
        <h2 className="t-heading">{title}</h2>
        <p className="mt-1 t-small text-muted">{description}</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">{children}</div>
    </section>
  );
}

export function HirePage() {
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const departments = useQuery({ queryKey: ["departments"], queryFn: api.departments, staleTime: 10 * 60_000 });
  const [general, setGeneral] = useState<string | null>(null);
  const { register, control, handleSubmit, setError, setFocus, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: empty,
  });
  const contractType = useWatch({ control, name: "contract_type" });
  const showEnd = contractType === "fixed_term" || contractType === "internship";

  const hire = useMutation({
    mutationFn: (body: HireInput) => hrisApi.hire(body),
    onSuccess: (person) => {
      qc.invalidateQueries({ queryKey: ["employees"] });
      toast({ tone: "success", title: "Employee hired", body: `${person.first_name} ${person.last_name} now has a file, a contract and a job history.` });
      navigate(`/people/${person.id}`);
    },
    onError: (e) => {
      const problem = toProblem(e, ALIASES);
      if (problem.field && (FIELD_NAMES as string[]).includes(problem.field)) {
        setError(problem.field as FieldName, { type: "server", message: problem.message });
        if (problem.field !== "manager") setFocus(problem.field as Exclude<FieldName, "manager">);
      } else {
        setGeneral(problem.message);
      }
    },
  });

  const onValid = (v: Values) => {
    if (hire.isPending) return; // a double click sends one request
    setGeneral(null);
    hire.mutate({
      first_name: v.first_name.trim(),
      last_name: v.last_name.trim(),
      work_email: v.work_email.trim(),
      job_title: v.job_title.trim(),
      department_id: Number(v.department_id),
      manager_id: v.manager?.id,
      location: v.location.trim(),
      employment_type: v.employment_type as HireInput["employment_type"],
      birth_date: v.birth_date,
      phone: v.phone.trim(),
      home_city: v.home_city.trim(),
      contract_type: v.contract_type as HireInput["contract_type"],
      start_date: v.start_date,
      end_date: showEnd && v.end_date ? v.end_date : undefined,
      weekly_hours: v.weekly_hours ? Number(v.weekly_hours) : undefined,
      probation_end: v.probation_end || undefined,
    });
  };

  const back = (
    <Link to="/directory" className="inline-flex w-fit items-center gap-1.5 t-small text-muted hover:text-ink">
      <ArrowLeft aria-hidden className="size-3.5" /> Directory
    </Link>
  );

  if (departments.isPending) return <div className="flex flex-col gap-6">{back}<Skeleton className="h-64 w-full" /></div>;
  if (departments.isError) return <div className="flex flex-col gap-6">{back}<ErrorState error={departments.error} onRetry={() => departments.refetch()} /></div>;

  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader title="Hire an employee" description="Create the employee record, first contract and job history in one step." />
      <form onSubmit={handleSubmit(onValid)} noValidate className="enter flex flex-col gap-8">
        <Section title="Person" description="Who is joining and how to reach them.">
          <TextField label="First name" autoComplete="off" error={errors.first_name?.message} {...register("first_name")} />
          <TextField label="Last name" autoComplete="off" error={errors.last_name?.message} {...register("last_name")} />
          <TextField label="Work email" type="email" autoComplete="off" className="sm:col-span-2" error={errors.work_email?.message} {...register("work_email")} />
          <TextField label="Date of birth" type="date" max={today()} error={errors.birth_date?.message} {...register("birth_date")} />
          <TextField label="Phone" type="tel" autoComplete="off" placeholder="+90 532 555 0101" error={errors.phone?.message} {...register("phone")} />
          <TextField label="Home city" autoComplete="off" className="sm:col-span-2" error={errors.home_city?.message} {...register("home_city")} />
        </Section>

        <Section title="Job" description="Where the person works and who they report to.">
          <TextField label="Job title" autoComplete="off" className="sm:col-span-2" error={errors.job_title?.message} {...register("job_title")} />
          <SelectField
            label="Department"
            placeholder="Choose a department"
            options={(departments.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))}
            error={errors.department_id?.message}
            {...register("department_id")}
          />
          <TextField label="Location" autoComplete="off" error={errors.location?.message} {...register("location")} />
          <SelectField label="Employment type" placeholder="Choose a type" options={options(EMPLOYMENT_TYPE)} error={errors.employment_type?.message} {...register("employment_type")} />
          <div className="sm:col-span-2">
            <Controller
              control={control}
              name="manager"
              render={({ field }) => (
                <ManagerPicker label="Manager (optional)" value={field.value} onChange={field.onChange} error={errors.manager?.message} hint="Type two letters of a name. Leave empty if the person has no manager." />
              )}
            />
          </div>
        </Section>

        <Section title="Contract" description="The first contract. It starts on the day the person joins.">
          <SelectField label="Contract type" placeholder="Choose a type" options={options(CONTRACT_TYPE)} error={errors.contract_type?.message} {...register("contract_type")} />
          <TextField label="Start date" type="date" error={errors.start_date?.message} {...register("start_date")} />
          {showEnd && (
            <TextField
              label={contractType === "fixed_term" ? "End date" : "End date (optional)"}
              type="date"
              error={errors.end_date?.message}
              {...register("end_date")}
            />
          )}
          <TextField
            label="Weekly hours (optional)"
            inputMode="decimal"
            autoComplete="off"
            hint="Empty means 40 hours for full time and contractors, 20 for part time."
            error={errors.weekly_hours?.message}
            {...register("weekly_hours")}
          />
          <TextField label="Probation ends (optional)" type="date" error={errors.probation_end?.message} {...register("probation_end")} />
        </Section>

        <div className="flex flex-col gap-3 border-t border-line pt-6">
          {general && <p role="alert" className="t-small text-danger">{general}</p>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={hire.isPending}>Hire employee</Button>
            <Button type="button" variant="secondary" onClick={() => navigate("/directory")}>Cancel</Button>
          </div>
        </div>
      </form>
    </div>
  );
}
