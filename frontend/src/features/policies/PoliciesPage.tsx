import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { ArrowLeft } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api, ApiError, type Policy, type PolicyInput } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { formatDate } from "@/features/requests/labels";

const CATEGORY: Record<string, string> = {
  leave: "Leave", payroll: "Pay", benefits: "Benefits", workplace: "Workplace",
  onboarding: "Onboarding", conduct: "Conduct", management: "For managers",
};
const VISIBILITY: Record<string, string> = { all: "Everyone", managers: "Managers and HR", hr: "People team only" };

function Visibility({ v }: { v: string }) {
  return v === "all" ? null : <StatusPill tone={v === "hr" ? "danger" : "info"}>{VISIBILITY[v]}</StatusPill>;
}

/** Minimal renderer for the handbook's heading/paragraph format (no HTML injection). */
function PolicyBody({ body }: { body: string }) {
  return (
    <div className="flex flex-col gap-3 measure">
      {body.split("\n").filter((l) => !l.startsWith("# ")).map((line, i) =>
        line.startsWith("## ") ? (
          <h3 key={i} className="pt-2 t-heading">{line.slice(3)}</h3>
        ) : line.trim() ? (
          <p key={i} className="t-body">{line}</p>
        ) : null,
      )}
    </div>
  );
}

function PolicyEditor({ open, onOpenChange, initial }: { open: boolean; onOpenChange: (o: boolean) => void; initial?: Policy }) {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [form, setForm] = useState<PolicyInput>(() => ({
    key: initial?.key ?? "",
    title: initial?.title ?? "",
    category: (initial?.category as PolicyInput["category"]) ?? "workplace",
    visibility: (initial?.visibility as PolicyInput["visibility"]) ?? "all",
    summary: initial?.summary ?? "",
    body: initial?.body ?? "# Title\n## First section\n",
  }));
  const save = useMutation({
    mutationFn: () => api.publishPolicy(form),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["policies"] });
      qc.invalidateQueries({ queryKey: ["policy", p.key] });
      toast({ tone: "success", title: `Published version ${p.version}`, body: "Ask HR uses it from now on." });
      onOpenChange(false);
      navigate(`/policies/${p.key}`);
    },
  });
  const set = <K extends keyof PolicyInput>(k: K, v: PolicyInput[K]) => setForm((f) => ({ ...f, [k]: v }));
  return (
    <Dialog open={open} onOpenChange={onOpenChange} side title={initial ? `New version of ${initial.title}` : "New policy"}
      description="Publishing keeps earlier versions for audit. Use ## at the start of a line for each section."
      footer={<><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate()}>Publish</Button></>}>
      <form className="flex flex-col gap-4" onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(); }}>
        <TextField label="Title" value={form.title} onChange={(e) => set("title", e.target.value)} />
        <TextField label="Key" hint="Lowercase letters, digits and hyphens. It stays the same across versions." value={form.key} disabled={!!initial} onChange={(e) => set("key", e.target.value)} />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="Category" value={form.category} onChange={(e) => set("category", e.target.value as PolicyInput["category"])} options={Object.entries(CATEGORY).map(([value, label]) => ({ value, label }))} />
          <SelectField label="Who can read it" value={form.visibility} onChange={(e) => set("visibility", e.target.value as PolicyInput["visibility"])} options={Object.entries(VISIBILITY).map(([value, label]) => ({ value, label }))} />
        </div>
        <TextField label="Summary" value={form.summary} maxLength={300} onChange={(e) => set("summary", e.target.value)} />
        <TextAreaField label="Text" rows={14} value={form.body} onChange={(e) => set("body", e.target.value)} />
        {save.isError && <p role="alert" className="t-small text-danger">{save.error instanceof ApiError ? save.error.message : "Not published."}</p>}
      </form>
    </Dialog>
  );
}

export function PoliciesPage() {
  const { can } = useAuth();
  const [editing, setEditing] = useState(false);
  const q = useQuery({ queryKey: ["policies"], queryFn: api.policies });
  const groups = (q.data ?? []).reduce<Record<string, Policy[]>>((acc, p) => ((acc[p.category] ??= []).push(p), acc), {});
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Policies" description="The Corvane handbook. Ask HR answers from these texts and links to the exact section it used."
        actions={can("policy:manage") ? <Button onClick={() => setEditing(true)}>New policy</Button> : undefined} />
      {q.isPending && <Skeleton className="h-64 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data?.length === 0 && <EmptyState title="No policies published yet">When the People team publishes a handbook policy it appears here, and Ask HR can cite it.</EmptyState>}
      <div className="grid gap-6 md:grid-cols-2">
        {Object.entries(groups).map(([cat, items]) => (
          <Panel key={cat} title={CATEGORY[cat] ?? cat}>
            <ul className="divide-y divide-line">
              {items.map((p) => (
                <li key={p.key} className="py-3 first:pt-0 last:pb-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link to={`/policies/${p.key}`} className="t-body font-[580] hover:text-accent">{p.title}</Link>
                    <Visibility v={p.visibility} />
                  </div>
                  <p className="t-small text-muted">{p.summary}</p>
                </li>
              ))}
            </ul>
          </Panel>
        ))}
      </div>
      {editing && <PolicyEditor open={editing} onOpenChange={setEditing} />}
    </div>
  );
}

export function PolicyPage() {
  const { key = "" } = useParams();
  const [search] = useSearchParams();
  const version = search.get("version") ? Number(search.get("version")) : undefined;
  const { can } = useAuth();
  const [editing, setEditing] = useState(false);
  const q = useQuery({ queryKey: ["policy", key, version], queryFn: () => api.policy(key, version) });
  const current = useQuery({ queryKey: ["policy", key, undefined], queryFn: () => api.policy(key), enabled: version !== undefined });
  const versions = useQuery({ queryKey: ["policy", key, "versions"], queryFn: () => api.policyVersions(key), enabled: can("policy:manage") });
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  const outdated = current.data && current.data.version !== p.version;
  return (
    <div className="flex flex-col gap-6">
      <Link to="/policies" className="inline-flex w-fit items-center gap-1.5 t-small text-muted hover:text-ink"><ArrowLeft aria-hidden className="size-3.5" /> Policies</Link>
      <PageHeader title={p.title} description={`Version ${p.version}, published ${formatDate(p.published_at)}.`}
        actions={<div className="flex items-center gap-2"><Visibility v={p.visibility} />{can("policy:manage") && <Button variant="secondary" size="sm" onClick={() => setEditing(true)}>Publish new version</Button>}</div>} />
      {outdated && (
        <p role="note" className="rounded-md border border-warning/25 bg-warning-soft px-4 py-3 t-small">
          This is an earlier version. <Link to={`/policies/${key}`} className="text-accent hover:underline">Read the current version ({current.data!.version})</Link>.
        </p>
      )}
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_260px]">
        <div className="rounded-md border border-line bg-surface px-6 py-5"><PolicyBody body={p.body ?? ""} /></div>
        {versions.data && (
          <Panel title="Versions">
            <ol className="flex flex-col gap-2">
              {versions.data.map((v) => (
                <li key={v.version}>
                  <Link to={`/policies/${key}?version=${v.version}`} className="t-small hover:text-accent" aria-current={v.version === p.version ? "page" : undefined}>
                    Version {v.version}, {formatDate(v.published_at)}
                  </Link>
                </li>
              ))}
            </ol>
          </Panel>
        )}
      </div>
      {editing && <PolicyEditor open={editing} onOpenChange={setEditing} initial={current.data ?? p} />}
    </div>
  );
}
