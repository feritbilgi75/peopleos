import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { Plus } from "lucide-react";
import { api, type Instance } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { STATE_LABEL, STATE_TONE, formatDate } from "./labels";

export function InstanceState({ i }: { i: Instance }) {
  return <StatusPill tone={STATE_TONE[i.state] ?? "neutral"}>{STATE_LABEL[i.state] ?? i.state}</StatusPill>;
}

export function RequestsPage() {
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["requests", "mine"], queryFn: api.myRequests });
  const columns: Column<Instance>[] = [
    {
      key: "title",
      header: "Request",
      cell: (i) => (
        <div className="min-w-0">
          <Link to={`/requests/${i.id}`} className="t-body font-[560] text-ink hover:text-accent" onClick={(e) => e.stopPropagation()}>
            {i.title}
          </Link>
          <p className="t-small text-muted">{i.definition_name}</p>
        </div>
      ),
    },
    { key: "state", header: "Status", cell: (i) => <InstanceState i={i} /> },
    { key: "step", header: "Now with", hideOnMobile: true, cell: (i) => <span className="t-small text-muted">{i.current_task ?? "Nobody, it's finished"}</span> },
    { key: "created", header: "Submitted", hideOnMobile: true, cell: (i) => <span className="t-small tabular text-muted">{formatDate(i.created_at)}</span> },
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="My requests"
        description="Leave, documents, onboarding and other requests you have sent. Each one shows who has it now and everything that happened to it."
        actions={
          <Button onClick={() => navigate("/requests/new")}>
            <Plus aria-hidden className="size-4" /> New request
          </Button>
        }
      />
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : q.data && q.data.length === 0 ? (
        <EmptyState title="No requests yet" action={<Button size="sm" onClick={() => navigate("/requests/new")}>Make your first request</Button>}>
          Book leave or ask the People team for a document. Your manager or HR gets it straight away.
        </EmptyState>
      ) : (
        <DataTable caption="My requests" columns={columns} rows={q.data} loading={q.isPending} rowKey={(i) => i.id} onRowClick={(i) => navigate(`/requests/${i.id}`)} />
      )}
    </div>
  );
}
