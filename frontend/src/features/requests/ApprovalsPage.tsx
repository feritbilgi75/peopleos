import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { useAuth } from "@/app/auth";
import { api, type InboxItem, type Instance } from "@/services/api";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Segmented, SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { InstanceState } from "./RequestsPage";
import { STATE_LABEL, formatDate, relative } from "./labels";

function Inbox() {
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["inbox"], queryFn: api.inbox, refetchInterval: 30_000 });
  const columns: Column<InboxItem>[] = [
    {
      key: "title",
      header: "Request",
      cell: (i) => (
        <div className="min-w-0">
          <p className="t-body font-[560]">{i.instance.title}</p>
          <p className="t-small text-muted">{i.instance.requester_name}</p>
        </div>
      ),
    },
    {
      key: "task",
      header: "Your step",
      cell: (i) => <StatusPill tone={i.kind === "fulfilment" ? "info" : "warning"}>{i.task_name}</StatusPill>,
    },
    { key: "since", header: "Waiting", hideOnMobile: true, cell: (i) => <span className="t-small text-muted">{relative(i.waiting_since)}</span> },
  ];
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (q.data?.length === 0)
    return <EmptyState title="Nothing waiting for you">Requests assigned to you, or to your team, appear here as soon as they are sent.</EmptyState>;
  return <DataTable caption="Waiting for your decision" columns={columns} rows={q.data} loading={q.isPending} rowKey={(i) => i.task_id} onRowClick={(i) => navigate(`/requests/${i.instance.id}`)} />;
}

function AllRequests() {
  const navigate = useNavigate();
  const [state, setState] = useState("");
  const q = useQuery({ queryKey: ["requests", "all", state], queryFn: () => api.allRequests({ state: state || undefined, limit: 100, offset: 0 }) });
  const columns: Column<Instance>[] = [
    { key: "title", header: "Request", cell: (i) => <div><p className="t-body font-[560]">{i.title}</p><p className="t-small text-muted">{i.requester_name}</p></div> },
    { key: "state", header: "Status", cell: (i) => <InstanceState i={i} /> },
    { key: "step", header: "Now with", hideOnMobile: true, cell: (i) => <span className="t-small text-muted">{i.current_task ?? ""}</span> },
    { key: "created", header: "Submitted", hideOnMobile: true, cell: (i) => <span className="t-small tabular text-muted">{formatDate(i.created_at)}</span> },
  ];
  return (
    <div className="flex flex-col gap-4">
      <SelectField label="Status" className="max-w-60" value={state} onChange={(e) => setState(e.target.value)} placeholder="Any status"
        options={Object.entries(STATE_LABEL).filter(([k]) => k !== "draft").map(([value, label]) => ({ value, label }))} />
      {q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
        <DataTable caption="All requests" columns={columns} rows={q.data?.items} loading={q.isPending} rowKey={(i) => i.id} onRowClick={(i) => navigate(`/requests/${i.id}`)} emptyText="No requests with this status." />
      )}
    </div>
  );
}

export function ApprovalsPage() {
  const { can } = useAuth();
  const [view, setView] = useState<"inbox" | "all">("inbox");
  const inbox = useQuery({ queryKey: ["inbox"], queryFn: api.inbox });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Approvals"
        description="Requests waiting for your decision. You can only decide steps assigned to you, never your own requests."
        actions={can("workflow:read:all") ? (
          <Segmented label="Approvals view" value={view} onChange={setView}
            options={[{ value: "inbox", label: "Waiting for me", count: inbox.data?.length }, { value: "all", label: "All requests" }]} />
        ) : undefined}
      />
      {view === "inbox" ? <Inbox /> : <AllRequests />}
    </div>
  );
}
