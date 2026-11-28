import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api } from "@/services/api";
import { orgApi, type OrgDepartment, type OrgPerson } from "@/services/hr/org";
import { Button } from "@/components/ui/Button";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { cn } from "@/lib/cn";
import { DepartmentTree } from "./DepartmentTree";
import {
  AssignPositionDialog,
  DepartmentDialog,
  ManagerDialog,
  type DepartmentMode,
} from "./OrgDialogs";
import { OrgNav } from "./OrgNav";
import { enterStep } from "./org-utils";

const PEOPLE_LIMIT = 100;

function DepartmentDetail({ dept, onSelectPerson, selectedPerson }: { dept: OrgDepartment; onSelectPerson: (id: number) => void; selectedPerson: number | null }) {
  const people = useQuery({
    queryKey: ["org", "people", dept.id],
    queryFn: () => api.employees({ department_id: dept.id, limit: PEOPLE_LIMIT, offset: 0 }),
  });
  return (
    <div className="flex flex-col gap-3">
      <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1">
        <dt className="t-small text-muted">Code</dt>
        <dd className="t-body tabular">{dept.code}</dd>
        <dt className="t-small text-muted">Head</dt>
        <dd className="t-body">{dept.head_name ?? "Not set"}</dd>
        <dt className="t-small text-muted">People</dt>
        <dd className="t-body tabular">{dept.member_count}</dd>
      </dl>
      {people.isPending && <Skeleton className="h-24 w-full" />}
      {people.isError && <ErrorState error={people.error} onRetry={() => people.refetch()} />}
      {people.data && people.data.items.length === 0 && (
        <p className="t-small text-muted">No one works in this department yet.</p>
      )}
      {people.data && people.data.items.length > 0 && (
        <>
          <ul aria-label={`People in ${dept.name}`} className="divide-y divide-line rounded-md border border-line">
            {people.data.items.map((p, i) => (
              <li key={p.id} className="enter" style={enterStep(i)}>
                <button
                  type="button"
                  onClick={() => onSelectPerson(p.id)}
                  aria-pressed={p.id === selectedPerson}
                  className={cn(
                    "flex w-full flex-col items-start px-3 py-2 text-left transition-colors duration-[var(--dur-fast)] hover:bg-sunken",
                    p.id === selectedPerson && "bg-accent-soft hover:bg-accent-soft",
                  )}
                >
                  <span className="t-body font-[550]">{p.first_name} {p.last_name}</span>
                  <span className="t-small text-muted">{p.job_title}</span>
                </button>
              </li>
            ))}
          </ul>
          {people.data.total > PEOPLE_LIMIT && (
            <p className="t-small text-muted">
              Showing the first {PEOPLE_LIMIT} of {people.data.total}.{" "}
              <Link className="text-accent hover:underline" to={`/directory?dept=${dept.id}`}>Open the directory</Link> to find others.
            </p>
          )}
        </>
      )}
    </div>
  );
}

function PersonLine({ p, onPick, current }: { p: OrgPerson; onPick: (id: number) => void; current?: boolean }) {
  return (
    <button
      type="button"
      onClick={() => onPick(p.id)}
      aria-current={current ? "true" : undefined}
      className={cn(
        "flex w-full flex-col items-start rounded-md px-3 py-2 text-left transition-colors duration-[var(--dur-fast)] hover:bg-sunken",
        current && "bg-accent-soft hover:bg-accent-soft",
      )}
    >
      <span className="t-body font-[550]">{p.first_name} {p.last_name}</span>
      <span className="t-small text-muted">{p.job_title}, {p.department_name}</span>
    </button>
  );
}

function ReportingLine({ employeeId, onPick }: { employeeId: number; onPick: (id: number) => void }) {
  const { can } = useAuth();
  const [managerOpen, setManagerOpen] = useState(false);
  const [positionOpen, setPositionOpen] = useState(false);
  const q = useQuery({ queryKey: ["org", "chart", employeeId], queryFn: () => orgApi.chart(employeeId) });
  if (q.isPending) return <Skeleton className="h-48 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const { person, chain, reports } = q.data;
  const manager = chain[0];
  const top = [...chain].reverse();
  const name = `${person.first_name} ${person.last_name}`;
  // `enter` is keyed by person so the whole chart settles in again when someone else is picked.
  return (
    <div key={person.id} className="enter flex flex-col gap-4">
      {can("org:manage") && (
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={() => setManagerOpen(true)}>Change manager</Button>
          <Button variant="secondary" size="sm" onClick={() => setPositionOpen(true)}>Assign position</Button>
        </div>
      )}
      <div aria-label={`Reporting line of ${name}`} role="group" className="flex flex-col gap-1">
        {top.length > 0 && <p className="t-small text-muted">Reports up through</p>}
        {top.map((p, i) => (
          <div key={p.id} className="enter" style={{ ...enterStep(i), marginInlineStart: `${i * 12}px` }}>
            <PersonLine p={p} onPick={onPick} />
          </div>
        ))}
        <div className="enter border-l-2 border-ink pl-1" style={{ ...enterStep(top.length), marginInlineStart: `${top.length * 12}px` }}>
          <PersonLine p={person} onPick={onPick} current />
        </div>
        <p className="mt-2 t-small text-muted">
          {reports.length === 0 ? "No direct reports" : `${reports.length} direct ${reports.length === 1 ? "report" : "reports"}`}
        </p>
        {reports.map((p, i) => (
          <div key={p.id} className="enter" style={{ ...enterStep(top.length + 1 + i), marginInlineStart: `${(top.length + 1) * 12}px` }}>
            <PersonLine p={p} onPick={onPick} />
          </div>
        ))}
      </div>
      <ManagerDialog
        open={managerOpen}
        onOpenChange={setManagerOpen}
        employeeId={person.id}
        employeeName={name}
        current={manager ? { id: manager.id, name: `${manager.first_name} ${manager.last_name}` } : null}
      />
      <AssignPositionDialog
        open={positionOpen}
        onOpenChange={setPositionOpen}
        employeeId={person.id}
        employeeName={name}
      />
    </div>
  );
}

/** /org (MODULE1_PLAN.md 3.2): department tree on the left, people and reporting line on the right. */
export function OrgPage() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const [dialog, setDialog] = useState<DepartmentMode | null>(null);
  const tree = useQuery({ queryKey: ["org", "tree"], queryFn: orgApi.tree });

  const deptId = params.get("department") ? Number(params.get("department")) : null;
  const personId = params.get("employee") ? Number(params.get("employee")) : null;
  const set = (patch: Record<string, string | null>) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const [k, v] of Object.entries(patch)) {
        if (v === null) next.delete(k);
        else next.set(k, v);
      }
      return next;
    });

  const nodes = tree.data ?? [];
  const selected = nodes.find((n) => n.id === deptId) ?? null;
  const manage = can("org:manage");

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Org chart"
        description="Departments, who heads them and who reports to whom. Everyone can read this. Only HR administrators change it."
        actions={
          manage && (
            <Button onClick={() => setDialog({ kind: "create", parentId: selected?.id })}>
              <Plus aria-hidden className="size-4" /> New department
            </Button>
          )
        }
      />
      <OrgNav />
      {tree.isPending && <Skeleton className="h-64 w-full" />}
      {tree.isError && <ErrorState error={tree.error} onRetry={() => tree.refetch()} />}
      {tree.data && nodes.length === 0 && (
        <EmptyState
          title="No departments yet"
          action={manage ? <Button onClick={() => setDialog({ kind: "create" })}>Create the first department</Button> : undefined}
        >
          Departments appear here once HR adds them.
        </EmptyState>
      )}
      {nodes.length > 0 && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
          <Panel title="Departments" description="Arrow keys move, right and left open and close a branch, Enter selects.">
            <DepartmentTree
              nodes={nodes}
              selectedId={selected?.id ?? null}
              onSelect={(id) => set({ department: String(id), employee: null })}
              label="Departments"
            />
          </Panel>
          <div className="flex flex-col gap-6">
            {selected ? (
              <Panel
                key={selected.id}
                title={selected.name}
                description="People in this department"
                className="enter"
                actions={
                  manage && (
                    <Button variant="secondary" size="sm" onClick={() => setDialog({ kind: "edit", department: selected })}>
                      Edit department
                    </Button>
                  )
                }
              >
                <DepartmentDetail dept={selected} onSelectPerson={(id) => set({ employee: String(id) })} selectedPerson={personId} />
              </Panel>
            ) : (
              <EmptyState title={personId ? "Pick a department to see its people" : "Pick a department"}>
                Choose a department on the left to see who works there, then choose a person to see their reporting line.
              </EmptyState>
            )}
            {personId && (
              <Panel title="Reporting line" description="Managers above, direct reports below">
                <ReportingLine employeeId={personId} onPick={(id) => set({ employee: String(id) })} />
              </Panel>
            )}
          </div>
        </div>
      )}
      <DepartmentDialog
        open={dialog !== null}
        onOpenChange={(o) => !o && setDialog(null)}
        mode={dialog ?? { kind: "create" }}
        nodes={nodes}
      />
    </div>
  );
}
