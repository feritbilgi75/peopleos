import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { ArrowLeft, Plus, Search } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { api, type EmployeeSummary } from "@/services/api";
import { payrollApi, type BenefitPlan, type BenefitPlanInput, type Enrollment } from "@/services/hr/payroll";
import { DataNotice, PERIOD_PATTERN, errorMessage, formatPeriod, linkClass, money } from "./shared";

const PLANS_KEY = ["payroll", "plans"] as const;
const KINDS = [
  { value: "meal", label: "Meal" },
  { value: "transport", label: "Transport" },
  { value: "health", label: "Health" },
  { value: "pension", label: "Pension" },
];
const kindLabel = (k: string) => KINDS.find((x) => x.value === k)?.label ?? k;
const AMOUNT = /^\d{1,9}(\.\d{1,2})?$/;
const thisMonth = () => new Date().toISOString().slice(0, 7);

type Errors = Partial<Record<"code" | "name" | "monthly" | "employer" | "form", string>>;

function PlanDialog({ plan, onClose }: { plan?: BenefitPlan; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [code, setCode] = useState("");
  const [name, setName] = useState(plan?.name ?? "");
  const [kind, setKind] = useState(plan?.kind ?? "meal");
  const [monthly, setMonthly] = useState(plan?.monthly_value ?? "");
  const [employer, setEmployer] = useState(plan?.employer_cost ?? "");
  const [taxable, setTaxable] = useState(plan?.taxable ?? false);
  const [errors, setErrors] = useState<Errors>({});
  const save = useMutation({
    mutationFn: () =>
      plan
        ? payrollApi.updatePlan(plan.id, { name: name.trim(), monthly_value: monthly, employer_cost: employer, taxable })
        : payrollApi.createPlan({ code, name: name.trim(), kind: kind as BenefitPlanInput["kind"], monthly_value: monthly, employer_cost: employer, taxable }),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: PLANS_KEY });
      toast({ tone: "success", title: plan ? "Plan updated" : "Plan created", body: p.name });
      onClose();
    },
    onError: (e) => setErrors({ form: errorMessage(e, "The plan was not saved.") }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const next: Errors = {};
    if (!plan && !/^[A-Z0-9_]+$/.test(code)) next.code = "Use capital letters, digits and underscores, for example MEAL_CARD.";
    if (!name.trim()) next.name = "Give the plan a name.";
    if (!AMOUNT.test(monthly)) next.monthly = "Enter an amount such as 1200 or 1200.50.";
    if (!AMOUNT.test(employer)) next.employer = "Enter an amount such as 1200 or 1200.50.";
    setErrors(next);
    if (Object.keys(next).length === 0) save.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={plan ? `Edit ${plan.code}` : "New benefit plan"}
      description="Values are per month, in Turkish lira."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="plan-form" loading={save.isPending}>{plan ? "Save changes" : "Create plan"}</Button>
        </>
      }
    >
      <form id="plan-form" onSubmit={submit} noValidate className="flex flex-col gap-4">
        {!plan && (
          <TextField label="Code" hint="Capital letters, digits and underscores. It cannot change later." value={code} error={errors.code}
            onChange={(e) => setCode(e.target.value.toUpperCase())} autoComplete="off" />
        )}
        <TextField label="Name" value={name} error={errors.name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
        {!plan && <SelectField label="Kind" value={kind} onChange={(e) => setKind(e.target.value)} options={KINDS} />}
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Value to the employee" value={monthly} error={errors.monthly} inputMode="decimal" onChange={(e) => setMonthly(e.target.value.trim())} />
          <TextField label="Cost to the employer" value={employer} error={errors.employer} inputMode="decimal" onChange={(e) => setEmployer(e.target.value.trim())} />
        </div>
        <label className="flex items-center gap-2 t-body">
          <input type="checkbox" checked={taxable} onChange={(e) => setTaxable(e.target.checked)} className="size-4 accent-[var(--color-accent)]" />
          Taxable benefit
        </label>
        {errors.form && <p role="alert" className="t-small text-danger">{errors.form}</p>}
      </form>
    </Dialog>
  );
}

function PlansPanel() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState<BenefitPlan | "new" | null>(null);
  const plans = useQuery({ queryKey: PLANS_KEY, queryFn: payrollApi.plans });
  const toggle = useMutation({
    mutationFn: (p: BenefitPlan) => payrollApi.updatePlan(p.id, { active: !p.active }),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: PLANS_KEY });
      toast({ tone: "success", title: p.active ? "Plan activated" : "Plan deactivated", body: p.name });
    },
    onError: (e) => toast({ tone: "error", title: "Not changed", body: errorMessage(e, "Try again.") }),
  });
  const manage = can("payroll:manage");

  const columns: Column<BenefitPlan>[] = [
    { key: "code", header: "Code", cell: (p) => <span className="tabular font-[560]">{p.code}</span> },
    { key: "name", header: "Name", cell: (p) => p.name },
    { key: "kind", header: "Kind", cell: (p) => kindLabel(p.kind), hideOnMobile: true },
    { key: "value", header: "Employee value", cell: (p) => money(p.monthly_value), className: "text-right tabular" },
    { key: "cost", header: "Employer cost", cell: (p) => money(p.employer_cost), className: "text-right tabular", hideOnMobile: true },
    { key: "taxable", header: "Taxable", cell: (p) => (p.taxable ? "Yes" : "No"), hideOnMobile: true },
    { key: "status", header: "Status", cell: (p) => <StatusPill tone={p.active ? "success" : "neutral"}>{p.active ? "Active" : "Inactive"}</StatusPill> },
    ...(manage
      ? [{
          key: "actions",
          header: "Actions",
          cell: (p: BenefitPlan) => (
            <div className="flex gap-1">
              <Button size="sm" variant="ghost" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}>Edit</Button>
              <Button size="sm" variant="ghost" aria-label={`${p.active ? "Deactivate" : "Activate"} ${p.name}`} loading={toggle.isPending && toggle.variables?.id === p.id} onClick={() => toggle.mutate(p)}>
                {p.active ? "Deactivate" : "Activate"}
              </Button>
            </div>
          ),
        }]
      : []),
  ];

  return (
    <Panel
      title="Benefit plans"
      description="What an employee can be enrolled in. A deactivated plan accepts no new enrolments."
      actions={manage && (
        <Button size="sm" onClick={() => setEditing("new")}>
          <Plus aria-hidden className="size-4" /> New plan
        </Button>
      )}
    >
      {plans.isError ? (
        <ErrorState error={plans.error} onRetry={() => plans.refetch()} />
      ) : (
        <div className={plans.data ? "enter" : undefined}>
          <DataTable caption="Benefit plans" columns={columns} rows={plans.data} rowKey={(p) => p.id} loading={plans.isPending} emptyText="No benefit plans yet." />
        </div>
      )}
      {editing && <PlanDialog plan={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
    </Panel>
  );
}

function EndDialog({ enrollment, onClose }: { enrollment: Enrollment; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [period, setPeriod] = useState(() => thisMonth());
  const [error, setError] = useState<string>();
  const end = useMutation({
    mutationFn: () => payrollApi.endEnrollment(enrollment.id, period),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["payroll", "benefits", enrollment.employee_id] });
      toast({ tone: "success", title: "Enrolment ended", body: `${enrollment.plan_name} until ${formatPeriod(period)}` });
      onClose();
    },
    onError: (e) => setError(errorMessage(e, "The enrolment was not ended.")),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!PERIOD_PATTERN.test(period)) return setError("Use the YYYY-MM format, for example 2026-12.");
    setError(undefined);
    end.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`End ${enrollment.plan_name}`}
      description="The last month the employee still receives this benefit."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="end-form" loading={end.isPending}>End enrolment</Button>
        </>
      }
    >
      <form id="end-form" onSubmit={submit} noValidate>
        <TextField label="Last period" hint="Year and month as YYYY-MM" value={period} error={error} inputMode="numeric" maxLength={7}
          onChange={(e) => { setPeriod(e.target.value.trim()); setError(undefined); }} autoComplete="off" />
      </form>
    </Dialog>
  );
}

function EmployeeBenefits({ employee, plans }: { employee: EmployeeSummary; plans: BenefitPlan[] }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [ending, setEnding] = useState<Enrollment | null>(null);
  const [planId, setPlanId] = useState("");
  const [start, setStart] = useState(() => thisMonth());
  const [error, setError] = useState<string>();
  const manage = can("payroll:manage");
  const key = ["payroll", "benefits", employee.id] as const;
  const list = useQuery({ queryKey: key, queryFn: () => payrollApi.employeeBenefits(employee.id) });
  const enroll = useMutation({
    mutationFn: () => payrollApi.enroll(employee.id, Number(planId), start),
    onSuccess: (en) => {
      qc.invalidateQueries({ queryKey: key });
      toast({ tone: "success", title: "Enrolled", body: `${employee.first_name} ${employee.last_name} in ${en.plan_name}` });
      setPlanId("");
    },
    onError: (e) => setError(errorMessage(e, "The enrolment was not saved.")),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!planId) return setError("Choose a plan.");
    if (!PERIOD_PATTERN.test(start)) return setError("Use the YYYY-MM format for the start month.");
    setError(undefined);
    enroll.mutate();
  };

  const columns: Column<Enrollment>[] = [
    { key: "plan", header: "Plan", cell: (en) => <span className="font-[560]">{en.plan_name}</span> },
    { key: "kind", header: "Kind", cell: (en) => kindLabel(en.kind), hideOnMobile: true },
    { key: "value", header: "Value", cell: (en) => money(en.monthly_value), className: "text-right tabular", hideOnMobile: true },
    { key: "from", header: "From", cell: (en) => formatPeriod(en.start_period) },
    { key: "to", header: "Until", cell: (en) => (en.end_period ? formatPeriod(en.end_period) : "Ongoing") },
    ...(manage
      ? [{
          key: "end",
          header: "Action",
          cell: (en: Enrollment) =>
            en.end_period === null ? (
              <Button size="sm" variant="secondary" aria-label={`End ${en.plan_name}`} onClick={() => setEnding(en)}>End</Button>
            ) : null,
        }]
      : []),
  ];

  return (
    <div className="enter flex flex-col gap-5">
      <p className="t-body">
        <span className="font-[600]">{employee.first_name} {employee.last_name}</span>
        <span className="text-muted">, {employee.job_title}</span>
      </p>
      {list.isError ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : (
        <DataTable caption={`Benefits of ${employee.first_name} ${employee.last_name}`} columns={columns} rows={list.data} rowKey={(en) => en.id} loading={list.isPending}
          emptyText="Not enrolled in any benefit plan." />
      )}
      {manage && (
        <form onSubmit={submit} noValidate className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <SelectField label="Enrol in" className="sm:w-64" value={planId} onChange={(e) => { setPlanId(e.target.value); setError(undefined); }} placeholder="Choose a plan"
            options={plans.filter((p) => p.active).map((p) => ({ value: String(p.id), label: p.name }))} />
          <TextField label="From" className="sm:w-36" value={start} inputMode="numeric" maxLength={7} autoComplete="off"
            onChange={(e) => { setStart(e.target.value.trim()); setError(undefined); }} />
          <Button type="submit" loading={enroll.isPending}>Enrol</Button>
        </form>
      )}
      {error && <p role="alert" className="t-small text-danger">{error}</p>}
      {ending && <EndDialog enrollment={ending} onClose={() => setEnding(null)} />}
    </div>
  );
}

function EnrolmentsPanel() {
  const plans = useQuery({ queryKey: PLANS_KEY, queryFn: payrollApi.plans });
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [employee, setEmployee] = useState<EmployeeSummary | null>(null);
  const found = useQuery({
    queryKey: ["payroll", "employee-search", term],
    queryFn: () => api.employees({ q: term, limit: 6, offset: 0 }),
    enabled: term.length > 0,
  });
  const search = (e: FormEvent) => {
    e.preventDefault();
    setTerm(text.trim());
  };
  return (
    <Panel title="Employee enrolments" description="Find an employee to see, add or end their benefits.">
      <div className="flex flex-col gap-5">
        <form onSubmit={search} className="flex flex-col gap-3 sm:flex-row sm:items-end" role="search">
          <TextField label="Find an employee" className="sm:w-80" value={text} placeholder="Name or job title" maxLength={80} autoComplete="off" onChange={(e) => setText(e.target.value)} />
          <Button type="submit" variant="secondary" loading={found.isFetching}>
            <Search aria-hidden className="size-4" /> Search
          </Button>
        </form>
        {found.isError && <ErrorState error={found.error} onRetry={() => found.refetch()} />}
        {found.data?.items.length === 0 && <p className="t-small text-muted">No one matches &ldquo;{term}&rdquo;.</p>}
        {found.data && found.data.items.length > 0 && (
          <ul className="enter flex max-w-xl flex-col divide-y divide-line rounded-md border border-line bg-surface" aria-label="People found">
            {found.data.items.map((p) => (
              <li key={p.id}>
                <button type="button" aria-pressed={employee?.id === p.id} onClick={() => setEmployee(p)}
                  className="flex w-full items-baseline justify-between gap-4 px-4 py-2.5 text-left hover:bg-sunken aria-pressed:bg-accent-soft">
                  <span className="t-body font-[560]">{p.first_name} {p.last_name}</span>
                  <span className="t-small text-muted">{p.job_title}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {!employee && !found.data && !found.isError && (
          <EmptyState title="Pick an employee">Search by name, then choose a person to open their benefit enrolments.</EmptyState>
        )}
        {employee && (plans.data
          ? <EmployeeBenefits key={employee.id} employee={employee} plans={plans.data} />
          : plans.isError ? <ErrorState error={plans.error} onRetry={() => plans.refetch()} /> : <Skeleton className="h-32 w-full" />)}
      </div>
    </Panel>
  );
}

/** /payroll/benefits: benefit plans and who is enrolled. Reading needs payroll:read; changing needs payroll:manage. */
export function BenefitsPage() {
  return (
    <div className="flex flex-col gap-6">
      <Link to="/payroll" className={`inline-flex w-fit items-center gap-1.5 t-small ${linkClass}`}>
        <ArrowLeft aria-hidden className="size-3.5" /> All payroll periods
      </Link>
      <PageHeader title="Benefit plans" description="Meal, transport, health and pension plans that flow into each payroll run." />
      <PlansPanel />
      <EnrolmentsPanel />
      <DataNotice />
    </div>
  );
}
