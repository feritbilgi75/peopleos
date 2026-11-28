import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { BellRing, Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Segmented, SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { lifecycleApi, type CaseKind, type CaseStatus, type CaseSummary } from "@/services/talent/lifecycle";
import {
  CaseStatusPill,
  DATE_LABEL,
  EXIT_REASON_LABEL,
  FormMessage,
  KEY,
  KIND_LABEL,
  PersonPicker,
  Progress,
  errorText,
  formatDate,
  useRefresh,
} from "./shared";

const PAGE = 25;
const STATUS_OPTIONS: { value: CaseStatus; label: string }[] = [
  { value: "draft", label: "Draft" },
  { value: "pending_approval", label: "Waiting for approval" },
  { value: "active", label: "In progress" },
  { value: "completed", label: "Completed" },
  { value: "rejected", label: "Rejected" },
  { value: "cancelled", label: "Cancelled" },
];

function NewCaseDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const toast = useToast();
  const refresh = useRefresh();
  const [kind, setKind] = useState<CaseKind>("offboarding");
  const [person, setPerson] = useState<number | null>(null);
  const [date, setDate] = useState("");
  const [reason, setReason] = useState("resignation");
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () =>
      lifecycleApi.createCase({
        kind,
        employee_id: person ?? 0,
        effective_date: date,
        exit_reason: kind === "offboarding" ? reason : null,
      }),
    onSuccess: (c) => {
      refresh();
      toast({ tone: "success", title: "Case opened", body: "It is a draft. Send it for approval when it is ready." });
      navigate(`/lifecycle/${c.summary.id}`);
    },
    onError: (e) => setError(errorText(e)),
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="New joiner or leaver case"
      description="Hires from recruiting open their own case. Use this for a leaver, or for a joiner who is already on the payroll."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={create.isPending} disabled={person === null || !date} onClick={() => create.mutate()}>Open case</Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <SelectField
          label="Type"
          value={kind}
          onChange={(e) => setKind(e.target.value as CaseKind)}
          options={[
            { value: "offboarding", label: "Leaver (offboarding)" },
            { value: "onboarding", label: "Joiner (onboarding)" },
          ]}
        />
        <PersonPicker value={person} onChange={setPerson} />
        <TextField label={kind === "offboarding" ? "Last working day" : "Start date"} type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        {kind === "offboarding" && (
          <SelectField
            label="Reason for leaving"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            options={Object.entries(EXIT_REASON_LABEL).map(([value, label]) => ({ value, label }))}
          />
        )}
        {error && <FormMessage>{error}</FormMessage>}
      </div>
    </Dialog>
  );
}

/** /lifecycle: every joiner and leaver case you may see, with progress in words. */
export function LifecyclePage() {
  const { can } = useAuth();
  const toast = useToast();
  const hr = can("lifecycle:manage");
  const [kind, setKind] = useState<"all" | CaseKind>("all");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState(false);
  const cases = useQuery({
    queryKey: [...KEY, "cases", kind, status, offset],
    queryFn: () =>
      lifecycleApi.cases({
        kind: kind === "all" ? undefined : kind,
        status: (status || undefined) as CaseStatus | undefined,
        limit: PAGE,
        offset,
      }),
  });
  const remind = useMutation({
    mutationFn: lifecycleApi.notifyOverdue,
    onSuccess: (r) =>
      toast(
        r.tasks === 0
          ? { tone: "success", title: "Nothing is overdue", body: "No new reminders were needed." }
          : { tone: "success", title: "Reminders sent", body: `${r.tasks} late ${r.tasks === 1 ? "task" : "tasks"} announced.` },
      ),
    onError: (e) => toast({ tone: "error", title: "Could not send reminders", body: errorText(e) }),
  });
  const columns: Column<CaseSummary>[] = [
    {
      key: "person",
      header: "Person",
      cell: (c) => (
        <Link to={`/lifecycle/${c.id}`} className="block hover:underline focus-visible:underline" aria-label={`Open the ${KIND_LABEL[c.kind as CaseKind].toLowerCase()} case of ${c.person_name}`}>
          <span className="block font-[550]">{c.person_name}</span>
          <span className="block t-small text-muted">
            <span className="md:hidden">{KIND_LABEL[c.kind as CaseKind]} · </span>
            {c.job_title ?? c.department_name}
          </span>
        </Link>
      ),
    },
    {
      key: "kind",
      header: "Type",
      hideOnMobile: true,
      cell: (c) => <StatusPill tone={c.kind === "onboarding" ? "info" : "neutral"}>{KIND_LABEL[c.kind as CaseKind]}</StatusPill>,
    },
    {
      key: "date",
      header: "Date",
      hideOnMobile: true,
      cell: (c) => <span className="tabular">{DATE_LABEL[c.kind as CaseKind]} {formatDate(c.effective_date)}</span>,
    },
    { key: "department", header: "Department", hideOnMobile: true, cell: (c) => c.department_name },
    { key: "status", header: "Status", cell: (c) => <CaseStatusPill status={c.status} /> },
    {
      key: "progress",
      header: "Progress",
      hideOnMobile: true,
      cell: (c) => (c.status === "active" || c.status === "completed" ? <Progress done={c.progress_done} total={c.progress_total} text={c.progress_text} /> : <span className="t-small text-muted">Not started</span>),
    },
  ];
  const filtered = kind !== "all" || status !== "";
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Joiners and leavers"
        description="Onboarding and offboarding cases: tasks for HR, managers and other teams, documents and access."
        actions={
          hr && (
            <>
              <Button variant="secondary" loading={remind.isPending} onClick={() => remind.mutate()}>
                <BellRing aria-hidden className="size-4" />Send overdue reminders
              </Button>
              <Button onClick={() => setCreating(true)}><Plus aria-hidden className="size-4" />New case</Button>
            </>
          )
        }
      />
      <div className="enter flex flex-wrap items-end gap-3">
        <Segmented
          label="Type"
          value={kind}
          onChange={(v) => { setKind(v); setOffset(0); }}
          options={[
            { value: "all", label: "All" },
            { value: "onboarding", label: "Joiners" },
            { value: "offboarding", label: "Leavers" },
          ]}
        />
        <SelectField
          label="Status"
          className="w-56"
          value={status}
          onChange={(e) => { setStatus(e.target.value); setOffset(0); }}
          placeholder="Any status"
          options={STATUS_OPTIONS}
        />
      </div>
      {cases.isError && <ErrorState error={cases.error} onRetry={() => void cases.refetch()} />}
      {cases.isPending && <Skeleton className="h-48 w-full" />}
      {cases.data && cases.data.total === 0 && (
        <EmptyState
          title={filtered ? "No cases match" : "No joiner or leaver cases yet"}
          action={hr && !filtered ? <Button onClick={() => setCreating(true)}>New case</Button> : undefined}
        >
          {filtered
            ? "Try another type or status."
            : hr
              ? "A hire decision in recruiting opens a joiner case by itself. Open a leaver case here."
              : "Cases appear here when you manage a person who joins or leaves, or when a task is assigned to you."}
        </EmptyState>
      )}
      {cases.data && cases.data.total > 0 && (
        <section className="enter flex flex-col gap-3" aria-label="Cases">
          <DataTable caption="Joiner and leaver cases" columns={columns} rows={cases.data.items} rowKey={(c) => c.id} />
          <Pagination total={cases.data.total} limit={PAGE} offset={offset} onChange={setOffset} />
        </section>
      )}
      {creating && <NewCaseDialog onClose={() => setCreating(false)} />}
    </div>
  );
}
