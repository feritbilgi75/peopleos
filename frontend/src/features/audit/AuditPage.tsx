import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ShieldCheck, ShieldAlert } from "lucide-react";
import { api, type Schemas } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";

type Ev = Schemas["AuditEventOut"];
const LIMIT = 25;
const TYPES = [
  ["", "All events"],
  ["auth.login.succeeded", "Sign-in succeeded"],
  ["auth.login.failed", "Sign-in failed"],
  ["auth.login.locked", "Sign-in blocked (locked)"],
  ["auth.logout", "Signed out"],
  ["access.denied", "Access denied"],
  ["data.sensitive_read", "Sensitive record viewed"],
] as const;
const label = Object.fromEntries(TYPES) as Record<string, string>;
const tone: Record<string, Tone> = { success: "success", failure: "danger", denied: "warning" };

export function AuditPage() {
  const [type, setType] = useState("");
  const [offset, setOffset] = useState(0);
  const events = useQuery({
    queryKey: ["audit", type, offset],
    queryFn: () => api.auditEvents({ limit: LIMIT, offset, event_type: type || undefined }),
    placeholderData: keepPreviousData,
  });
  const verify = useQuery({ queryKey: ["audit-verify"], queryFn: api.auditVerify, enabled: false, retry: false });

  const columns: Column<Ev>[] = [
    {
      key: "when",
      header: "When",
      cell: (e) => <span className="tabular t-small">{new Date(e.occurred_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "medium" })}</span>,
    },
    { key: "event", header: "Event", cell: (e) => label[e.event_type] ?? e.event_type },
    { key: "outcome", header: "Outcome", cell: (e) => <StatusPill tone={tone[e.outcome] ?? "neutral"}>{e.outcome}</StatusPill> },
    { key: "actor", header: "Actor", cell: (e) => <span className="t-small">{e.actor_label ?? "—"}</span>, hideOnMobile: true },
    { key: "target", header: "Target", cell: (e) => <span className="t-small text-muted">{e.target ?? "—"}</span>, hideOnMobile: true },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Audit log"
        description="Security events in order. Each entry includes a hash of the previous one, so edits or deletions break the chain and show up in verification."
        actions={
          <Button variant="secondary" loading={verify.isFetching} onClick={() => verify.refetch()}>
            Verify integrity
          </Button>
        }
      />
      {verify.data && (
        <div
          role="status"
          className={`flex items-center gap-3 rounded-md border px-4 py-3 t-small ${verify.data.valid ? "border-success/25 bg-success-soft" : "border-danger/30 bg-danger-soft"}`}
        >
          {verify.data.valid ? <ShieldCheck aria-hidden className="size-4 text-success" /> : <ShieldAlert aria-hidden className="size-4 text-danger" />}
          {verify.data.valid
            ? `Chain intact. ${verify.data.checked} events verified.`
            : `Chain broken at event ${verify.data.broken_at_event_id}. ${verify.data.checked} events verified before it. Treat later entries as untrusted and investigate.`}
        </div>
      )}
      {verify.isError && <ErrorState error={verify.error} />}

      <label className="sm:w-72">
        <span className="sr-only">Event type</span>
        <select
          value={type}
          onChange={(e) => { setType(e.target.value); setOffset(0); }}
          className="h-10 w-full rounded-md border border-line-strong bg-surface px-3 t-body hover:border-muted"
        >
          {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </label>

      {events.isError ? (
        <ErrorState error={events.error} onRetry={() => events.refetch()} />
      ) : (
        <div>
          <DataTable caption="Audit events" columns={columns} rows={events.data?.items} rowKey={(e) => e.id} loading={events.isPending} emptyText="No events of this type yet." />
          {events.data && <Pagination total={events.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
        </div>
      )}
    </div>
  );
}
