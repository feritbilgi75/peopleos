import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Plus, Users } from "lucide-react";
import { useAuth } from "@/app/auth";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Segmented } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { recruitingApi, type RequisitionSummary } from "@/services/talent/recruiting";
import { LinkButton, REQUISITION_STATUS, Status } from "./shared";

type Filter = "all" | "pending" | "open" | "on_hold" | "ended" | "draft";

const FILTERS: { value: Filter; label: string; match: (r: RequisitionSummary) => boolean }[] = [
  { value: "all", label: "All", match: () => true },
  { value: "pending", label: "Needs approval", match: (r) => r.status === "pending" },
  { value: "open", label: "Open", match: (r) => r.status === "open" },
  { value: "on_hold", label: "On hold", match: (r) => r.status === "on_hold" },
  { value: "draft", label: "Drafts", match: (r) => r.status === "draft" },
  { value: "ended", label: "Closed", match: (r) => r.status === "closed" || r.status === "cancelled" },
];

/** "12 applicants, 3 in interview, 1 at offer": the pipeline in words, not a bar. */
function pipelineText(r: RequisitionSummary): string {
  if (r.applicants === 0) return "No applicants yet";
  const n = (stage: string) => r.stage_counts.find((c) => c.stage === stage)?.count ?? 0;
  const parts = [`${r.applicants} ${r.applicants === 1 ? "applicant" : "applicants"}`];
  if (n("interview")) parts.push(`${n("interview")} in interview`);
  if (n("offer")) parts.push(`${n("offer")} at offer`);
  return parts.join(", ");
}

/** /recruiting: every requisition the caller may see, with its status and pipeline in words. */
export function RecruitingPage() {
  const { can } = useAuth();
  const [filter, setFilter] = useState<Filter>("all");
  const q = useQuery({ queryKey: ["recruiting", "requisitions"], queryFn: () => recruitingApi.requisitions() });
  const rows = q.data;
  const shown = useMemo(() => rows?.filter(FILTERS.find((f) => f.value === filter)!.match), [rows, filter]);
  const options = FILTERS.map((f) => ({ value: f.value, label: f.label, count: rows?.filter(f.match).length }));

  const columns: Column<RequisitionSummary>[] = [
    {
      key: "title",
      header: "Role",
      cell: (r) => (
        <div className="min-w-0">
          <Link to={`/recruiting/requisitions/${r.id}`} className="font-[560] text-accent hover:underline">
            {r.title}
          </Link>
          <p className="t-small text-muted">{r.department_name}</p>
        </div>
      ),
    },
    { key: "hm", header: "Hiring manager", hideOnMobile: true, cell: (r) => r.hiring_manager_name },
    { key: "status", header: "Status", cell: (r) => <Status map={REQUISITION_STATUS} value={r.status} /> },
    {
      key: "filled",
      header: "Filled",
      className: "tabular",
      cell: (r) => `${r.hired_count} of ${r.headcount}`,
    },
    { key: "pipeline", header: "Pipeline", hideOnMobile: true, cell: (r) => <span className="t-small text-muted">{pipelineText(r)}</span> },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Hiring"
        description="Open requisitions and where their candidates stand. Scores and stages are advice for people, never decisions."
        actions={
          <>
            {can("recruit:manage") && (
              <LinkButton to="/recruiting/candidates">
                <Users aria-hidden className="size-4" />
                Candidates
              </LinkButton>
            )}
            {can("recruit:requisition:create") && (
              <LinkButton to="/recruiting/requisitions/new" variant="primary">
                <Plus aria-hidden className="size-4" />
                New requisition
              </LinkButton>
            )}
          </>
        }
      />
      <Segmented label="Filter requisitions" value={filter} onChange={setFilter} options={options} />
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : rows?.length === 0 ? (
        <EmptyState
          title="No requisitions yet"
          action={
            can("recruit:requisition:create") ? (
              <LinkButton to="/recruiting/requisitions/new" variant="primary">New requisition</LinkButton>
            ) : undefined
          }
        >
          A requisition describes a role to fill. Once HR approves it, candidates can apply.
        </EmptyState>
      ) : (
        <div className="enter">
          <DataTable
            caption="Requisitions"
            columns={columns}
            rows={shown}
            loading={q.isPending}
            rowKey={(r) => r.id}
            emptyText="No requisitions in this view."
          />
        </div>
      )}
    </div>
  );
}
