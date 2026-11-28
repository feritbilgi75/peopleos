import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import * as Tabs from "@radix-ui/react-tabs";
import { ArrowUpRight, Lock, Search, UserPlus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api, type EmployeeProfile } from "@/services/api";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { day } from "@/features/people/format";
import type { Schemas } from "@/services/api";

type Row = Schemas["EmployeeSummary"];
const LIMIT = 25;

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

const money = (v: string | number, currency: string) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency, maximumFractionDigits: 0 }).format(Number(v));

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[9rem_1fr] gap-3 py-2">
      <dt className="t-small text-muted">{label}</dt>
      <dd className="t-body">{value}</dd>
    </div>
  );
}

function CompensationTab({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["compensation", id], queryFn: () => api.compensation(id), retry: false });
  if (q.isPending) return <Skeleton className="h-24 w-full" />;
  if (q.isError) return <ErrorState error={q.error} />;
  const c = q.data;
  return (
    <dl className="divide-y divide-line">
      <Field label="Annual base" value={<span className="tabular">{money(c.annual_base, c.currency)}</span>} />
      <Field label="Bonus target" value={<span className="tabular">{Number(c.bonus_target_pct)}%</span>} />
      <Field label="Pay grade" value={c.pay_grade} />
      <Field label="Effective from" value={day(c.effective_from)} />
    </dl>
  );
}

function LeaveTab({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["leave", id], queryFn: () => api.leave(id), retry: false });
  if (q.isPending) return <Skeleton className="h-24 w-full" />;
  if (q.isError) return <ErrorState error={q.error} />;
  return (
    <dl className="divide-y divide-line">
      {q.data.map((b) => (
        <Field
          key={b.leave_type}
          label={b.leave_type[0]!.toUpperCase() + b.leave_type.slice(1)}
          value={<span className="tabular">{Number(b.remaining_days)} of {Number(b.entitled_days)} days left</span>}
        />
      ))}
    </dl>
  );
}

function ProfileSheet({ id, onClose }: { id: number; onClose: () => void }) {
  const { user, can } = useAuth();
  const q = useQuery({ queryKey: ["employee", id], queryFn: () => api.employee(id) });
  const p: EmployeeProfile | undefined = q.data;
  const isSelf = user?.employee_id === id;
  const showComp = isSelf || can("compensation:read:all");
  const showLeave = p?.view === "full";
  const tabClass =
    "h-9 border-b-2 border-transparent px-1 t-small font-[550] text-muted data-[state=active]:border-accent data-[state=active]:text-ink";

  return (
    <Dialog side open onOpenChange={(o) => !o && onClose()} title={p ? `${p.first_name} ${p.last_name}` : "Employee"} description={p?.job_title}>
      {q.isPending && <Skeleton className="h-40 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {p && (
        <Link
          to={`/people/${id}`}
          className="enter mb-4 inline-flex min-h-9 items-center gap-1.5 t-small font-[550] text-accent hover:underline"
        >
          Open file
          <ArrowUpRight aria-hidden className="size-3.5" />
        </Link>
      )}
      {p && (
        <Tabs.Root defaultValue="profile">
          <Tabs.List aria-label="Employee record" className="mb-4 flex gap-5 border-b border-line">
            <Tabs.Trigger value="profile" className={tabClass}>Profile</Tabs.Trigger>
            {showLeave && <Tabs.Trigger value="leave" className={tabClass}>Leave</Tabs.Trigger>}
            {showComp && <Tabs.Trigger value="pay" className={tabClass}>Compensation</Tabs.Trigger>}
          </Tabs.List>
          <Tabs.Content value="profile">
            <div className="mb-3 flex flex-wrap gap-2">
              {p.relationship === "self" && <StatusPill tone="info">You</StatusPill>}
              {p.relationship === "report" && <StatusPill tone="info">Reports to you</StatusPill>}
              <StatusPill tone="neutral">{p.view === "full" ? "Full profile" : "Basic profile"}</StatusPill>
            </div>
            <dl className="divide-y divide-line">
              <Field label="Department" value={p.department_name} />
              <Field label="Work email" value={<a className="text-accent hover:underline" href={`mailto:${p.work_email}`}>{p.work_email}</a>} />
              <Field label="Location" value={p.location} />
              {p.view === "full" && (
                <>
                  <Field label="Employee number" value={<span className="tabular">{p.employee_number}</span>} />
                  <Field label="Hire date" value={day(p.hire_date)} />
                  <Field label="Employment" value={p.employment_type?.replace("_", " ")} />
                  <Field label="Phone" value={<span className="tabular">{p.phone}</span>} />
                  <Field label="Home city" value={p.home_city} />
                  <Field label="Date of birth" value={day(p.birth_date)} />
                </>
              )}
            </dl>
            {p.view !== "full" && (
              <p className="mt-4 flex gap-2 rounded-md bg-sunken px-3 py-2.5 t-small text-muted">
                <Lock aria-hidden className="mt-0.5 size-3.5 shrink-0" />
                Personal details are visible to this person, their managers and HR. The server returned only the basic profile.
              </p>
            )}
          </Tabs.Content>
          {showLeave && <Tabs.Content value="leave"><LeaveTab id={id} /></Tabs.Content>}
          {showComp && <Tabs.Content value="pay"><CompensationTab id={id} /></Tabs.Content>}
        </Tabs.Root>
      )}
    </Dialog>
  );
}

export function DirectoryPage() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const [text, setText] = useState(params.get("q") ?? "");
  const q = useDebounced(text.trim());
  const dept = params.get("dept") ? Number(params.get("dept")) : undefined;
  const offset = Number(params.get("offset") ?? 0) || 0;
  const selected = params.get("employee") ? Number(params.get("employee")) : null;

  const update = (patch: Record<string, string | null>) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const [k, v] of Object.entries(patch)) {
        if (v === null || v === "") next.delete(k);
        else next.set(k, v);
      }
      return next;
    });

  useEffect(() => {
    if ((params.get("q") ?? "") !== q) update({ q: q || null, offset: null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  const departments = useQuery({ queryKey: ["departments"], queryFn: api.departments, staleTime: 10 * 60_000 });
  const page = useQuery({
    queryKey: ["employees", q, dept, offset],
    queryFn: () => api.employees({ q: q || undefined, department_id: dept, limit: LIMIT, offset }),
    placeholderData: keepPreviousData,
  });

  const columns: Column<Row>[] = [
    {
      key: "name",
      header: "Name",
      cell: (r) => (
        <div className="min-w-0">
          <button type="button" className="truncate text-left font-[560] hover:text-accent" onClick={(e) => { e.stopPropagation(); update({ employee: String(r.id) }); }}>
            {r.first_name} {r.last_name}
          </button>
          <p className="truncate t-small text-muted md:hidden">{r.job_title}</p>
        </div>
      ),
    },
    { key: "title", header: "Job title", cell: (r) => r.job_title, hideOnMobile: true },
    { key: "department", header: "Department", cell: (r) => r.department_name, hideOnMobile: true },
    { key: "location", header: "Location", cell: (r) => <span className="text-muted">{r.location}</span>, hideOnMobile: true },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="People directory"
        description="Find colleagues across Corvane. Open a row for a quick look, or open the full employee file. Everyone here is fictional."
        actions={
          can("employee:write") && (
            <Link
              to="/people/new"
              className="inline-flex h-9 items-center gap-2 rounded-md bg-accent px-4 t-body font-[550] text-white hover:bg-accent-hover"
            >
              <UserPlus aria-hidden className="size-4" />
              Hire someone
            </Link>
          )
        }
      />
      <div className="flex flex-col gap-3 sm:flex-row">
        <label className="relative flex-1">
          <span className="sr-only">Search by name or job title</span>
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-subtle" />
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Search by name or job title"
            maxLength={80}
            className="h-10 w-full rounded-md border border-line-strong bg-surface pl-9 pr-3 t-body placeholder:text-subtle hover:border-muted focus-visible:border-accent"
          />
        </label>
        <label className="sm:w-60">
          <span className="sr-only">Department</span>
          <select
            value={dept ?? ""}
            onChange={(e) => update({ dept: e.target.value || null, offset: null })}
            className="h-10 w-full rounded-md border border-line-strong bg-surface px-3 t-body hover:border-muted"
          >
            <option value="">All departments</option>
            {departments.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </label>
      </div>

      {page.isError ? (
        <ErrorState error={page.error} onRetry={() => page.refetch()} />
      ) : (
        <div>
          <DataTable
            caption="Employees"
            columns={columns}
            rows={page.data?.items}
            rowKey={(r) => r.id}
            loading={page.isPending}
            onRowClick={(r) => update({ employee: String(r.id) })}
            emptyText={q ? `No one matches "${q}". Try a shorter name or another department.` : dept ? "No employees in this department." : "There are no employees to show."}
          />
          {page.data && <Pagination total={page.data.total} limit={LIMIT} offset={offset} onChange={(o) => update({ offset: String(o) })} />}
        </div>
      )}
      {selected && <ProfileSheet id={selected} onClose={() => update({ employee: null })} />}
    </div>
  );
}
