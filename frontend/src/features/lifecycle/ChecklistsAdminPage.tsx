import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Segmented, SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { lifecycleApi, type CaseKind, type Options, type Template, type TemplateItemInput } from "@/services/talent/lifecycle";
import { CATEGORY_LABEL, DOCUMENT_LABEL, FormMessage, KEY, KIND_LABEL, OWNER_LABEL, errorText, useRefresh } from "./shared";

type Draft = {
  title: string;
  category: TemplateItemInput["category"];
  owner_kind: TemplateItemInput["owner_kind"];
  owner_department_id: string;
  offset_days: string;
  system_key: string;
  document_type: string;
};

const blank = (): Draft => ({
  title: "",
  category: "task",
  owner_kind: "hr",
  owner_department_id: "",
  offset_days: "0",
  system_key: "",
  document_type: "",
});

const fromItem = (i: Template["items"][number]): Draft => ({
  title: i.title,
  category: i.category as Draft["category"],
  owner_kind: i.owner_kind as Draft["owner_kind"],
  owner_department_id: i.owner_department_id === null ? "" : String(i.owner_department_id),
  offset_days: String(i.offset_days),
  system_key: i.system_key ?? "",
  document_type: i.document_type ?? "",
});

const toInput = (d: Draft): TemplateItemInput => ({
  title: d.title.trim(),
  category: d.category,
  owner_kind: d.owner_kind,
  owner_department_id: d.owner_kind === "department" && d.owner_department_id ? Number(d.owner_department_id) : null,
  offset_days: Number(d.offset_days),
  system_key: d.category === "access_grant" || d.category === "access_revoke" ? d.system_key || null : null,
  document_type: d.category === "document" ? d.document_type || null : null,
});

const optionsOf = (labels: Record<string, string>, keys?: string[]) =>
  (keys ?? Object.keys(labels)).map((value) => ({ value, label: labels[value] ?? value }));

function ItemFields({
  n,
  kind,
  item,
  options,
  onChange,
  onRemove,
}: {
  n: number;
  kind: CaseKind;
  item: Draft;
  options: Options;
  onChange: (next: Draft) => void;
  onRemove: () => void;
}) {
  const set = (patch: Partial<Draft>) => onChange({ ...item, ...patch });
  const categories = Object.keys(CATEGORY_LABEL).filter((c) => (kind === "onboarding" ? c !== "access_revoke" : c !== "access_grant"));
  const access = item.category === "access_grant" || item.category === "access_revoke";
  return (
    <fieldset className="enter grid gap-3 rounded-md border border-line bg-surface p-4 md:grid-cols-2">
      <legend className="px-1 t-small font-[600] text-muted">Item {n + 1}</legend>
      <TextField className="md:col-span-2" label="Title" value={item.title} maxLength={120} onChange={(e) => set({ title: e.target.value })} />
      <SelectField
        label="Kind of item"
        value={item.category}
        onChange={(e) => set({ category: e.target.value as Draft["category"], owner_kind: e.target.value === "document" ? "hr" : item.owner_kind })}
        options={optionsOf(CATEGORY_LABEL, categories)}
      />
      {item.category === "document" ? (
        <SelectField
          label="Document"
          value={item.document_type}
          onChange={(e) => set({ document_type: e.target.value })}
          placeholder="Choose a document"
          options={optionsOf(DOCUMENT_LABEL, options.document_types)}
        />
      ) : access ? (
        <SelectField
          label="System"
          value={item.system_key}
          onChange={(e) => set({ system_key: e.target.value })}
          placeholder="Choose a system"
          options={options.systems.map((s) => ({ value: s.key, label: s.name }))}
        />
      ) : (
        <span aria-hidden className="hidden md:block" />
      )}
      {item.category !== "document" && (
        <SelectField
          label="Owner"
          value={item.owner_kind}
          onChange={(e) => set({ owner_kind: e.target.value as Draft["owner_kind"] })}
          options={optionsOf(OWNER_LABEL)}
        />
      )}
      {item.category !== "document" && item.owner_kind === "department" && (
        <SelectField
          label="Department"
          value={item.owner_department_id}
          onChange={(e) => set({ owner_department_id: e.target.value })}
          placeholder="Choose a department"
          options={options.departments.map((d) => ({ value: String(d.id), label: d.name }))}
        />
      )}
      <TextField
        label={kind === "onboarding" ? "Days from the start date" : "Days from the last day"}
        hint="Use a minus sign for days before."
        type="number"
        min={-90}
        max={365}
        value={item.offset_days}
        onChange={(e) => set({ offset_days: e.target.value })}
      />
      <div className="flex items-end justify-end md:col-span-2">
        <Button size="sm" variant="ghost" aria-label={`Remove item ${n + 1}`} onClick={onRemove}>
          <Trash2 aria-hidden className="size-4" />Remove
        </Button>
      </div>
    </fieldset>
  );
}

function Editor({ template, options, onClose }: { template: Template | null; options: Options; onClose: () => void }) {
  const toast = useToast();
  const refresh = useRefresh();
  const [kind, setKind] = useState<CaseKind>((template?.kind as CaseKind | undefined) ?? "onboarding");
  const [name, setName] = useState(template?.name ?? "");
  const [department, setDepartment] = useState("");
  const [items, setItems] = useState<Draft[]>(template ? template.items.map(fromItem) : [blank()]);
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => {
      const body = items.map(toInput);
      return template
        ? lifecycleApi.updateTemplate(template.id, { name, items: body })
        : lifecycleApi.createTemplate({ kind, name, department_id: department ? Number(department) : null, items: body });
    },
    onSuccess: (t) => {
      refresh();
      toast({ tone: "success", title: "Checklist saved", body: `Version ${t.version} is in use for new cases. Open cases keep their version.` });
      onClose();
    },
    onError: (e) => setError(errorText(e)),
  });
  return (
    <Dialog
      open
      side
      onOpenChange={(o) => !o && onClose()}
      title={template ? `Edit ${template.name}` : "New checklist"}
      description={template ? `Saving creates version ${template.version + 1}. Cases that are open keep the version they started with.` : "A checklist is the list of tasks, documents and access changes a case starts with."}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={save.isPending} disabled={name.trim().length < 2 || items.length === 0} onClick={() => { setError(null); save.mutate(); }}>
            Save checklist
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <TextField label="Name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        {!template && (
          <>
            <SelectField
              label="For"
              value={kind}
              onChange={(e) => setKind(e.target.value as CaseKind)}
              options={[
                { value: "onboarding", label: "Joiners (onboarding)" },
                { value: "offboarding", label: "Leavers (offboarding)" },
              ]}
            />
            <SelectField
              label="Department"
              hint="Leave empty to use it for everyone without a department checklist."
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
              placeholder="Everyone"
              options={options.departments.map((d) => ({ value: String(d.id), label: d.name }))}
            />
          </>
        )}
        <div className="flex flex-col gap-3">
          {items.map((it, n) => (
            <ItemFields
              key={n}
              n={n}
              kind={kind}
              item={it}
              options={options}
              onChange={(next) => setItems(items.map((x, i) => (i === n ? next : x)))}
              onRemove={() => setItems(items.filter((_, i) => i !== n))}
            />
          ))}
          <div>
            <Button variant="secondary" size="sm" onClick={() => setItems([...items, blank()])}>
              <Plus aria-hidden className="size-4" />Add item
            </Button>
          </div>
        </div>
        {error && <FormMessage>{error}</FormMessage>}
      </div>
    </Dialog>
  );
}

function summaryOf(t: Template): string {
  const count = (c: string) => t.items.filter((i) => i.category === c).length;
  const access = count("access_grant") + count("access_revoke");
  return `${t.items.length} items: ${count("task")} tasks, ${count("document")} documents, ${access} access changes`;
}

/** /admin/checklists: the checklist templates HR keeps. A change makes a new version. */
export function ChecklistsAdminPage() {
  const [kind, setKind] = useState<CaseKind>("onboarding");
  const [editing, setEditing] = useState<Template | "new" | null>(null);
  const templates = useQuery({ queryKey: [...KEY, "templates"], queryFn: () => lifecycleApi.templates() });
  const options = useQuery({ queryKey: [...KEY, "options"], queryFn: lifecycleApi.options, staleTime: 60_000 });
  const shown = templates.data?.filter((t) => t.kind === kind) ?? [];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Checklists"
        description="The standard tasks, documents and access changes for joiners and leavers. A department checklist wins over the general one."
        actions={<Button disabled={!options.data} onClick={() => setEditing("new")}><Plus aria-hidden className="size-4" />New checklist</Button>}
      />
      <div className="enter">
        <Segmented
          label="Checklist type"
          value={kind}
          onChange={setKind}
          options={[
            { value: "onboarding", label: `${KIND_LABEL.onboarding}s` },
            { value: "offboarding", label: `${KIND_LABEL.offboarding}s` },
          ]}
        />
      </div>
      {templates.isError && <ErrorState error={templates.error} onRetry={() => void templates.refetch()} />}
      {templates.isPending && <Skeleton className="h-40 w-full" />}
      {templates.data && shown.length === 0 && (
        <EmptyState title="No checklist yet" action={<Button disabled={!options.data} onClick={() => setEditing("new")}>New checklist</Button>}>
          Without a checklist, a case cannot be sent for approval.
        </EmptyState>
      )}
      {shown.length > 0 && (
        <ul className="enter flex flex-col divide-y divide-line rounded-md border border-line bg-surface px-4" aria-label="Checklists">
          {shown.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3">
              <div className="min-w-0">
                <p className="font-[550]">{t.name}</p>
                <p className="t-small text-muted">
                  {t.department_name ?? "Everyone"} · {summaryOf(t)}
                </p>
              </div>
              <span className="inline-flex items-center gap-3">
                <StatusPill tone="neutral">Version {t.version}</StatusPill>
                <Button size="sm" variant="secondary" disabled={!options.data} aria-label={`Edit ${t.name}`} onClick={() => setEditing(t)}>Edit</Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {editing && options.data && (
        <Editor template={editing === "new" ? null : editing} options={options.data} onClose={() => setEditing(null)} />
      )}
    </div>
  );
}
