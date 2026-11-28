import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import { orgApi, type OrgHeadcountLine } from "@/services/hr/org";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { cn } from "@/lib/cn";
import { OrgNav } from "./OrgNav";
import { fte, indentLabel } from "./org-utils";

type Line = OrgHeadcountLine & { total?: boolean };

/** Filled against budget as a bar. The numbers beside it carry the meaning, the bar is a glance. */
function Fill({ filled, budget }: { filled: number; budget: number }) {
  const ratio = budget > 0 ? Math.min(filled / budget, 1) : filled > 0 ? 1 : 0;
  return (
    <span className="flex items-center justify-end gap-2">
      <span
        role="img"
        aria-label={`${fte(filled)} of ${fte(budget)} FTE filled`}
        className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-sunken sm:block"
      >
        <span className={cn("block h-full origin-left rounded-full", filled > budget ? "bg-danger" : "bg-muted")} style={{ width: `${ratio * 100}%` }} />
      </span>
      <span>{fte(filled)}</span>
    </span>
  );
}

function Variance({ v }: { v: number }) {
  if (v > 0) return <StatusPill tone="danger">Over by {fte(v)}</StatusPill>;
  if (v === 0) return <StatusPill tone="success">On budget</StatusPill>;
  return <StatusPill tone="neutral">Under by {fte(-v)}</StatusPill>;
}

/** /org/headcount (MODULE1_PLAN.md 3.2): budgeted against filled FTE for each department. */
export function HeadcountPage() {
  const { can } = useAuth();
  const hr = can("employee:read:all");
  const [asOf, setAsOf] = useState("");
  const [dept, setDept] = useState("");

  const tree = useQuery({ queryKey: ["org", "tree"], queryFn: orgApi.tree, enabled: hr });
  const q = useQuery({
    queryKey: ["org", "headcount", asOf, dept],
    queryFn: () => orgApi.headcount({ as_of: asOf || undefined, department_id: dept ? Number(dept) : undefined }),
  });

  const rows: Line[] | undefined = q.data && [
    ...q.data.rows,
    {
      department_id: 0,
      department_code: "",
      department_name: "Total",
      depth: 1,
      ...q.data.totals,
      total: true,
    },
  ];

  const columns: Column<Line>[] = [
    {
      key: "dept",
      header: "Department",
      cell: (r) =>
        r.total ? (
          <strong className="font-[600]">Total</strong>
        ) : (
          <span className="flex flex-col">
            <span className="font-[550]" style={{ paddingInlineStart: `${(r.depth - 1) * 16}px` }}>{r.department_name}</span>
            <span className="t-small text-muted tabular" style={{ paddingInlineStart: `${(r.depth - 1) * 16}px` }}>{r.department_code}</span>
          </span>
        ),
    },
    { key: "budget", header: "Budgeted", className: "tabular text-right", cell: (r) => <span className={cn(r.total && "font-[600]")}>{fte(r.budgeted_fte)}</span> },
    { key: "filled", header: "Filled", className: "tabular text-right", cell: (r) => <Fill filled={r.filled_fte} budget={r.budgeted_fte} /> },
    { key: "open", header: "Open", hideOnMobile: true, className: "tabular text-right", cell: (r) => <span className={cn(r.total && "font-[600]")}>{fte(r.open_fte)}</span> },
    { key: "variance", header: "Against budget", cell: (r) => <Variance v={r.variance_fte} /> },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Headcount"
        description={
          hr
            ? "Budgeted, filled and open FTE for each department. Budget counts active and frozen positions. Part-time counts as half."
            : "Budgeted, filled and open FTE for the departments you head. Part-time counts as half."
        }
      />
      <OrgNav />
      <div className="grid gap-4 sm:grid-cols-2 lg:max-w-xl">
        <TextField
          label="As of"
          type="date"
          value={asOf}
          onChange={(e) => setAsOf(e.target.value)}
          hint="Leave empty for today. Hires after this date and leavers before it are left out."
        />
        {hr && (
          <SelectField
            label="Department"
            value={dept}
            onChange={(e) => setDept(e.target.value)}
            placeholder="All departments"
            options={(tree.data ?? []).map((n) => ({ value: String(n.id), label: indentLabel(n.depth, n.name) }))}
          />
        )}
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <div className="enter">
          <DataTable
            caption="Headcount per department: budgeted, filled and open FTE, and the gap to budget"
            columns={columns}
            rows={rows}
            rowKey={(r) => (r.total ? "total" : r.department_id)}
            loading={q.isPending}
            emptyText="No departments to show."
          />
          {q.data && (
            <p className="mt-3 t-small text-muted">
              Counted on {new Date(q.data.as_of).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })}.
              Open is never below zero; a department over budget shows the excess in the last column.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
