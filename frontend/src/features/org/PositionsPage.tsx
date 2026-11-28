import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Pencil, Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { orgApi, type OrgPosition, type PositionStatus } from "@/services/hr/org";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { OrgNav } from "./OrgNav";
import { PositionDialog, type PositionMode } from "./OrgDialogs";
import { fte, indentLabel, statusLabel, statusTone } from "./org-utils";

/** /org/positions (MODULE1_PLAN.md 3.2): the budget, one row per position. */
export function PositionsPage() {
  const { can } = useAuth();
  const manage = can("org:manage");
  const [dept, setDept] = useState("");
  const [status, setStatus] = useState<"" | PositionStatus>("");
  const [dialog, setDialog] = useState<PositionMode | null>(null);

  const tree = useQuery({ queryKey: ["org", "tree"], queryFn: orgApi.tree });
  const list = useQuery({
    queryKey: ["org", "positions", dept, status],
    queryFn: () => orgApi.positions({ department_id: dept ? Number(dept) : undefined, status: status || undefined }),
  });
  // The reports-to choices need every position, whatever the filters say.
  const all = useQuery({ queryKey: ["org", "positions", "", ""], queryFn: () => orgApi.positions({}), enabled: manage });

  const byId = useMemo(() => new Map((all.data ?? list.data ?? []).map((p) => [p.id, p])), [all.data, list.data]);

  const columns: Column<OrgPosition>[] = [
    {
      key: "code",
      header: "Position",
      cell: (p) => (
        <span className="flex flex-col">
          <span className="font-[550]">{p.title}</span>
          <span className="t-small text-muted tabular">{p.code}</span>
        </span>
      ),
    },
    { key: "dept", header: "Department", hideOnMobile: true, cell: (p) => p.department_name },
    { key: "grade", header: "Grade", hideOnMobile: true, cell: (p) => p.pay_grade },
    { key: "reports", header: "Reports to", hideOnMobile: true, cell: (p) => (p.reports_to_position_id ? (byId.get(p.reports_to_position_id)?.code ?? "—") : "—"), className: "tabular" },
    { key: "budget", header: "Budget (FTE)", className: "tabular text-right", cell: (p) => fte(p.budgeted_fte) },
    { key: "filled", header: "Filled", hideOnMobile: true, className: "tabular text-right", cell: (p) => fte(p.filled_fte) },
    { key: "open", header: "Open", className: "tabular text-right", cell: (p) => fte(p.open_fte) },
    { key: "status", header: "Status", cell: (p) => <StatusPill tone={statusTone[p.status]}>{statusLabel[p.status]}</StatusPill> },
    ...(manage
      ? [{
          key: "edit",
          header: "Actions",
          cell: (p: OrgPosition) => (
            <Button variant="ghost" size="sm" aria-label={`Edit position ${p.code}`} onClick={() => setDialog({ kind: "edit", position: p })}>
              <Pencil aria-hidden className="size-3.5" /> Edit
            </Button>
          ),
        } satisfies Column<OrgPosition>]
      : []),
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Positions"
        description="Each position is a budgeted seat with a grade. Open FTE is budget minus people in it. Part-time counts as half."
        actions={
          manage && (
            <Button onClick={() => setDialog({ kind: "create" })}>
              <Plus aria-hidden className="size-4" /> New position
            </Button>
          )
        }
      />
      <OrgNav />
      <div className="grid gap-4 sm:grid-cols-2 lg:max-w-xl">
        <SelectField
          label="Department"
          value={dept}
          onChange={(e) => setDept(e.target.value)}
          placeholder="All departments"
          options={(tree.data ?? []).map((n) => ({ value: String(n.id), label: indentLabel(n.depth, n.name) }))}
        />
        <SelectField
          label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value as "" | PositionStatus)}
          placeholder="Any status"
          options={(["active", "frozen", "closed"] as const).map((s) => ({ value: s, label: statusLabel[s] }))}
        />
      </div>
      {list.isError ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : (
        <div className="enter">
          <DataTable
            caption="Positions with department, grade, budget, people in them and status"
            columns={columns}
            rows={list.data}
            rowKey={(p) => p.id}
            loading={list.isPending}
            emptyText="No positions match these filters."
          />
        </div>
      )}
      <PositionDialog
        open={dialog !== null}
        onOpenChange={(o) => !o && setDialog(null)}
        mode={dialog ?? { kind: "create" }}
        nodes={tree.data ?? []}
        positions={all.data ?? []}
      />
    </div>
  );
}
