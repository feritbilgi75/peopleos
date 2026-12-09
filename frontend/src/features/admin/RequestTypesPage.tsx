import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { api, ApiError, type Definition, type DefinitionInput } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog, Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { documentsApi, type Team } from "@/features/requests/documentsApi";
import { ASSIGNEE_LABEL } from "@/features/requests/labels";

type FieldDraft = DefinitionInput["fields"][number] & { optionsText?: string };
type Draft = Omit<DefinitionInput, "fields"> & { fields: FieldDraft[] };

const FIELD_TYPES = [
  { value: "text", label: "Short text" },
  { value: "textarea", label: "Long text" },
  { value: "date", label: "Date" },
  { value: "number", label: "Number" },
  { value: "select", label: "Choice" },
];
const CATEGORIES = [
  { value: "general", label: "Other" },
  { value: "document", label: "Documents" },
  { value: "onboarding", label: "New colleagues" },
  { value: "leave", label: "Time off (books leave on approval)" },
];
const APPROVERS = Object.entries(ASSIGNEE_LABEL).map(([value, label]) => ({ value, label }));

function toDraft(d?: Definition): Draft {
  if (!d)
    return {
      key: null, name: "", description: "", category: "general",
      fields: [{ name: "subject", label: "Subject", type: "text", required: true, options: [] }],
      steps: [{ name: "Line manager approval", assignee: "manager" }],
      fulfilment_group: null, fulfilment_name: null,
    };
  return {
    key: d.key, name: d.name, description: d.description, category: d.category as Draft["category"],
    fields: d.fields.map((f) => ({ ...f, type: f.type as FieldDraft["type"], options: f.options ?? [], optionsText: (f.options ?? []).join(", ") })),
    steps: d.steps.map((s) => ({ name: s.name, assignee: s.assignee })),
    fulfilment_group: (d.fulfilment_group as Draft["fulfilment_group"]) ?? null,
    fulfilment_name: d.fulfilment_name,
  };
}

function teamHint(t: Team | undefined): string | undefined {
  if (!t) return undefined;
  if (t.approvers === 0) return `Nobody in ${t.name} can approve yet, so this request type would be refused.`;
  return `${t.approvers} ${t.approvers === 1 ? "person" : "people"} in ${t.name} can approve.`;
}

function move<T>(xs: T[], i: number, by: number): T[] {
  const j = i + by;
  if (j < 0 || j >= xs.length) return xs;
  const out = [...xs];
  const a = out[i] as T;
  out[i] = out[j] as T;
  out[j] = a;
  return out;
}

function slug(s: string) {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 40) || "field";
}

function Builder({ initial, onClose }: { initial?: Definition; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [d, setD] = useState<Draft>(() => toDraft(initial));
  // Department queues (FR-WORKFLOW-013): a step can go to IT, Finance and so on.
  const teams = useQuery({ queryKey: ["workflow-teams"], queryFn: documentsApi.teams });
  const teamByValue = new Map((teams.data ?? []).map((t) => [`dept:${t.code}`, t]));
  const stepApprovers = [
    ...APPROVERS,
    ...[...teamByValue].map(([value, t]) => ({ value, label: `${t.name} team` })),
  ];
  const save = useMutation({
    mutationFn: () =>
      api.saveDefinition({
        ...d,
        fields: d.fields.map(({ optionsText, ...f }) => ({
          ...f,
          options: f.type === "select" ? (optionsText ?? "").split(",").map((o) => o.trim()).filter(Boolean) : [],
        })),
        fulfilment_name: d.fulfilment_group ? d.fulfilment_name : null,
      }),
    onSuccess: (def) => {
      qc.invalidateQueries({ queryKey: ["definitions"] });
      toast({ tone: "success", title: `Saved ${def.name}, version ${def.version}`, body: "New requests use it now. Requests already running keep their version." });
      onClose();
    },
  });
  const setField = (i: number, patch: Partial<FieldDraft>) => setD((s) => ({ ...s, fields: s.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) }));
  const setStep = (i: number, patch: Partial<Draft["steps"][number]>) => setD((s) => ({ ...s, steps: s.steps.map((f, j) => (j === i ? { ...f, ...patch } : f)) }));
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side title={initial ? `Edit ${initial.name}` : "New request type"}
      description={initial ? `Saving creates version ${initial.version + 1}.` : "Define the form people fill in and who approves it, in order."}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate()}>Save</Button></>}>
      <div className="flex flex-col gap-6">
        <section className="flex flex-col gap-4">
          <TextField label="Name" value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} />
          <TextField label="Description" value={d.description ?? ""} maxLength={300} onChange={(e) => setD({ ...d, description: e.target.value })} />
          <SelectField label="Category" value={d.category} disabled={!!initial} options={CATEGORIES} onChange={(e) => setD({ ...d, category: e.target.value as Draft["category"] })}
            hint={d.category === "leave" ? "Needs fields named leave_type, start_date and end_date." : undefined} />
        </section>

        <fieldset className="flex flex-col gap-3">
          <legend className="t-heading">Form fields</legend>
          {d.fields.map((f, i) => (
            <div key={i} className="flex flex-col gap-2 rounded-md border border-line p-3">
              <div className="grid gap-2 sm:grid-cols-[1fr_150px]">
                <TextField label="Label" value={f.label} onChange={(e) => setField(i, { label: e.target.value, ...(initial ? {} : { name: slug(e.target.value) }) })} />
                <SelectField label="Type" value={f.type} options={FIELD_TYPES} onChange={(e) => setField(i, { type: e.target.value as FieldDraft["type"] })} />
              </div>
              {f.type === "select" && <TextField label="Choices" hint="Separate with commas." value={f.optionsText ?? ""} onChange={(e) => setField(i, { optionsText: e.target.value })} />}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="flex items-center gap-2 t-small">
                  <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={f.required ?? true} onChange={(e) => setField(i, { required: e.target.checked })} /> Required
                </label>
                <span className="flex gap-1">
                  <Button variant="ghost" size="sm" aria-label={`Move ${f.label || "field"} up`} disabled={i === 0} onClick={() => setD({ ...d, fields: move(d.fields, i, -1) })}><ArrowUp aria-hidden className="size-4" /></Button>
                  <Button variant="ghost" size="sm" aria-label={`Move ${f.label || "field"} down`} disabled={i === d.fields.length - 1} onClick={() => setD({ ...d, fields: move(d.fields, i, 1) })}><ArrowDown aria-hidden className="size-4" /></Button>
                  <Button variant="ghost" size="sm" aria-label={`Remove ${f.label || "field"}`} onClick={() => setD({ ...d, fields: d.fields.filter((_, j) => j !== i) })}><Trash2 aria-hidden className="size-4" /></Button>
                </span>
              </div>
            </div>
          ))}
          <Button variant="secondary" size="sm" className="w-fit" disabled={d.fields.length >= 20}
            onClick={() => setD({ ...d, fields: [...d.fields, { name: `field_${d.fields.length + 1}`, label: "", type: "text", required: true, options: [] }] })}>
            <Plus aria-hidden className="size-4" /> Add field
          </Button>
        </fieldset>

        <fieldset className="flex flex-col gap-3">
          <legend className="t-heading">Approval steps</legend>
          <p className="t-small text-muted">Steps run in this order. Nobody can approve their own request.</p>
          {d.steps.map((s, i) => (
            <div key={i} className="flex flex-col gap-2 rounded-md border border-line p-3">
              <TextField label={`Step ${i + 1}`} value={s.name} onChange={(e) => setStep(i, { name: e.target.value })} />
              <div className="flex items-end gap-2">
                <SelectField label="Approver" className="flex-1" value={s.assignee} options={stepApprovers}
                  hint={teamHint(teamByValue.get(s.assignee))}
                  onChange={(e) => setStep(i, { assignee: e.target.value })} />
                <span className="flex gap-1 pb-1">
                  <Button variant="ghost" size="sm" aria-label={`Move step ${i + 1} up`} disabled={i === 0} onClick={() => setD({ ...d, steps: move(d.steps, i, -1) })}><ArrowUp aria-hidden className="size-4" /></Button>
                  <Button variant="ghost" size="sm" aria-label={`Remove step ${i + 1}`} disabled={d.steps.length === 1} onClick={() => setD({ ...d, steps: d.steps.filter((_, j) => j !== i) })}><Trash2 aria-hidden className="size-4" /></Button>
                </span>
              </div>
            </div>
          ))}
          <Button variant="secondary" size="sm" className="w-fit" disabled={d.steps.length >= 6}
            onClick={() => setD({ ...d, steps: [...d.steps, { name: "People team review", assignee: "hr" }] })}>
            <Plus aria-hidden className="size-4" /> Add step
          </Button>
        </fieldset>

        <fieldset className="flex flex-col gap-3">
          <legend className="t-heading">After approval</legend>
          <SelectField label="Follow-up task" value={d.fulfilment_group ?? ""} placeholder="None, approval ends the request"
            options={APPROVERS.filter((a) => a.value !== "manager")} onChange={(e) => setD({ ...d, fulfilment_group: (e.target.value || null) as Draft["fulfilment_group"] })} />
          {d.fulfilment_group && <TextField label="Task name" value={d.fulfilment_name ?? ""} onChange={(e) => setD({ ...d, fulfilment_name: e.target.value })} />}
        </fieldset>
        {save.isError && <p role="alert" className="t-small text-danger">{save.error instanceof ApiError ? save.error.message : "Not saved."}</p>}
      </div>
    </Dialog>
  );
}

export function RequestTypesPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["definitions"], queryFn: api.definitions });
  const [editing, setEditing] = useState<Definition | "new" | null>(null);
  const [retiring, setRetiring] = useState<Definition | null>(null);
  const retire = useMutation({
    mutationFn: (key: string) => api.retireDefinition(key),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["definitions"] });
      toast({ tone: "success", title: "Request type retired", body: "Running requests finish normally." });
      setRetiring(null);
    },
  });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Request types" description="The forms and approval routes behind every request. Changes create a new version; requests already running keep the version they started with."
        actions={<Button onClick={() => setEditing("new")}><Plus aria-hidden className="size-4" /> New request type</Button>} />
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      <ul className="flex flex-col gap-3">
        {q.data?.map((d) => (
          <li key={d.key} className="flex flex-col gap-3 rounded-md border border-line bg-surface p-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <p className="t-body font-[600]">{d.name}</p>
                <StatusPill tone="neutral">Version {d.version}</StatusPill>
              </div>
              <p className="t-small text-muted">{d.description}</p>
              <p className="pt-1.5 t-small">
                {d.fields.length} field{d.fields.length === 1 ? "" : "s"}. Route: {d.steps.map((s) => s.name).join(", then ")}
                {d.fulfilment_name ? `, then ${d.fulfilment_name}` : ""}.
              </p>
            </div>
            <div className="flex shrink-0 gap-2">
              <Button size="sm" variant="secondary" onClick={() => setEditing(d)}>Edit</Button>
              <Button size="sm" variant="ghost" onClick={() => setRetiring(d)}>Retire</Button>
            </div>
          </li>
        ))}
      </ul>
      {editing && <Builder initial={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
      <ConfirmDialog open={!!retiring} onOpenChange={(o) => !o && setRetiring(null)} title={`Retire ${retiring?.name}?`}
        body="People can no longer start this request. Requests already running are not affected." confirmLabel="Retire" destructive
        busy={retire.isPending} onConfirm={() => retiring && retire.mutate(retiring.key)} />
    </div>
  );
}
