import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog, Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { careerApi, type CareerCritical } from "@/services/talent/career";
import { PlanEditor } from "./PlanEditor";
import { CareerLinks, FormMessage, KEY, errorText } from "./shared";

const MIN_TEXT = 10;
const riskTone: Record<string, Tone> = { low: "neutral", medium: "warning", high: "danger" };
const riskText: Record<string, string> = { low: "Low risk of loss", medium: "Medium risk of loss", high: "High risk of loss" };

function MarkDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [position, setPosition] = useState("");
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const positions = useQuery({ queryKey: [...KEY, "positions"], queryFn: careerApi.positions });
  const options = (positions.data ?? [])
    .filter((p) => !p.critical && p.status === "active")
    .map((p) => ({ value: String(p.position_id), label: `${p.title} (${p.department_name})` }));
  const save = useMutation({
    mutationFn: () => careerApi.markCritical(Number(position), reason.trim()),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Marked as critical", body: c.title });
      onClose();
    },
    onError: (e) => setMessage(errorText(e)),
  });
  const submit = () => {
    if (!position) return setMessage("Choose a position.");
    if (reason.trim().length < MIN_TEXT) return setMessage(`Write a reason of at least ${MIN_TEXT} characters.`);
    setMessage(null);
    save.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Mark a position as critical"
      description="Only critical positions get a succession plan."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={save.isPending} onClick={submit}>Mark as critical</Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <SelectField label="Position" value={position} placeholder={positions.isPending ? "Loading positions…" : "Choose a position"} options={options} onChange={(e) => setPosition(e.target.value)} />
        <TextAreaField label="Why is it critical?" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} rows={3} hint={`${MIN_TEXT} to 300 characters.`} />
        {message && <FormMessage>{message}</FormMessage>}
      </div>
    </Dialog>
  );
}

function PlanLoader({ c, onClose }: { c: CareerCritical; onClose: () => void }) {
  const plan = useQuery({ queryKey: [...KEY, "plan", c.plan_id], queryFn: () => careerApi.plan(c.plan_id as number), enabled: c.plan_id !== null, gcTime: 0 });
  if (c.plan_id !== null && plan.isError) {
    return (
      <Dialog open onOpenChange={(o) => !o && onClose()} title="Succession plan">
        <ErrorState error={plan.error} onRetry={() => void plan.refetch()} />
      </Dialog>
    );
  }
  if (c.plan_id !== null && !plan.data) return null;
  return <PlanEditor position={{ id: c.position_id, title: c.title }} plan={plan.data ?? null} onClose={onClose} />;
}

/** /careers/succession: critical positions and their succession plans. HR only. */
export function SuccessionPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [marking, setMarking] = useState(false);
  const [editing, setEditing] = useState<CareerCritical | null>(null);
  const [unmarking, setUnmarking] = useState<CareerCritical | null>(null);
  const q = useQuery({ queryKey: [...KEY, "critical"], queryFn: careerApi.critical });
  const unmark = useMutation({
    mutationFn: (id: number) => careerApi.unmarkCritical(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Critical mark removed" });
      setUnmarking(null);
    },
    onError: (e) => {
      toast({ tone: "error", title: "Could not remove the mark", body: errorText(e) });
      setUnmarking(null);
    },
  });
  const columns: Column<CareerCritical>[] = [
    {
      key: "position",
      header: "Position",
      cell: (c) => (
        <div className="min-w-0">
          <p className="font-[550]">{c.title}</p>
          <p className="t-small text-muted">{c.department_name}</p>
        </div>
      ),
    },
    { key: "incumbent", header: "Incumbent", hideOnMobile: true, cell: (c) => c.plan_id === null ? <span className="text-muted">No plan yet</span> : c.incumbent_name ?? <span className="text-muted">None named</span> },
    { key: "risk", header: "Risk", hideOnMobile: true, cell: (c) => c.risk_of_loss ? <StatusPill tone={riskTone[c.risk_of_loss] ?? "neutral"}>{riskText[c.risk_of_loss] ?? c.risk_of_loss}</StatusPill> : <span className="text-muted">Not assessed</span> },
    { key: "successors", header: "Successors", cell: (c) => <span className="tabular">{c.successors_total === 0 ? "None" : `${c.successors_ready_now} of ${c.successors_total} ready now`}</span> },
    {
      key: "warnings",
      header: "Warnings",
      cell: (c) =>
        c.warnings.length === 0 ? (
          <StatusPill tone="success">Covered</StatusPill>
        ) : (
          <span className="flex flex-wrap gap-1.5">{c.warnings.map((w) => <StatusPill key={w.code} tone="warning">{w.text}</StatusPill>)}</span>
        ),
    },
    {
      key: "actions",
      header: "",
      className: "text-right",
      cell: (c) => (
        <span className="inline-flex flex-wrap justify-end gap-2">
          <Button size="sm" variant="secondary" aria-label={`${c.plan_id === null ? "Create plan for" : "Open plan for"} ${c.title}`} onClick={() => setEditing(c)}>
            {c.plan_id === null ? "Create plan" : "Open plan"}
          </Button>
          {c.plan_id === null && <Button size="sm" variant="ghost" aria-label={`Remove critical mark from ${c.title}`} onClick={() => setUnmarking(c)}>Remove mark</Button>}
        </span>
      ),
    },
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Succession"
        description="Critical positions, who holds them and who could step in. Only HR sees this screen, and every read is audited."
        actions={<Button onClick={() => setMarking(true)}><Plus aria-hidden className="size-4" />Mark a position as critical</Button>}
      />
      <CareerLinks current="succession" can={can} />
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.isPending ? (
        <Skeleton className="h-56 w-full" />
      ) : q.data.items.length === 0 ? (
        <EmptyState title="No critical positions yet" action={<Button variant="secondary" onClick={() => setMarking(true)}>Mark a position as critical</Button>}>
          Mark the posts the company cannot leave empty. Each one then gets a succession plan with ranked successors.
        </EmptyState>
      ) : (
        <div className="enter flex flex-col gap-3">
          <p className="t-body measure">
            <span className="tabular">{q.data.pool.critical_total}</span> critical positions. <span className="tabular">{q.data.pool.with_plan}</span> have a plan and{" "}
            <span className="tabular">{q.data.pool.with_ready_successor}</span> have a successor who is ready now.{" "}
            {q.data.pool.without_ready_successor > 0
              ? `${q.data.pool.without_ready_successor} still have nobody ready.`
              : "Every one has somebody ready."}
          </p>
          <DataTable caption="Critical positions" columns={columns} rows={q.data.items} rowKey={(c) => c.position_id} />
        </div>
      )}
      {marking && <MarkDialog onClose={() => setMarking(false)} />}
      {editing && <PlanLoader key={editing.position_id} c={editing} onClose={() => setEditing(null)} />}
      <ConfirmDialog
        open={unmarking !== null}
        onOpenChange={(o) => !o && setUnmarking(null)}
        title="Remove the critical mark?"
        body={unmarking ? `${unmarking.title} will no longer be a critical position.` : ""}
        confirmLabel="Remove mark"
        destructive
        busy={unmark.isPending}
        onConfirm={() => unmarking && unmark.mutate(unmarking.position_id)}
      />
    </div>
  );
}
