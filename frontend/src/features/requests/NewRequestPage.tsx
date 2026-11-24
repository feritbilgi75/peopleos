import { useMemo, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowLeft, ChevronRight } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api, ApiError, type Definition, type FormFieldSpec } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { newIdempotencyKey } from "@/lib/id";
import { ASSIGNEE_LABEL } from "./labels";

const CATEGORY_LABEL: Record<string, string> = {
  leave: "Time off",
  document: "Documents",
  onboarding: "New colleagues",
  general: "Other",
};

function DefinitionPicker({ defs }: { defs: Definition[] }) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {defs.map((d) => (
        <li key={d.key}>
          <Link
            to={`/requests/new/${d.key}`}
            className="group flex h-full items-start justify-between gap-3 rounded-md border border-line bg-surface p-4 transition-colors duration-[var(--dur-fast)] hover:border-accent"
          >
            <span className="min-w-0">
              <span className="block t-small text-muted">{CATEGORY_LABEL[d.category] ?? d.category}</span>
              <span className="block t-body font-[600] text-ink group-hover:text-accent">{d.name}</span>
              <span className="block pt-1 t-small text-muted">{d.description}</span>
            </span>
            <ChevronRight aria-hidden className="mt-1 size-4 shrink-0 text-subtle" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

function optionLabel(o: string) {
  return o.charAt(0).toUpperCase() + o.slice(1);
}

function DynamicField({ f, value, onChange, error }: { f: FormFieldSpec; value: string; onChange: (v: string) => void; error?: string }) {
  const label = f.required ? f.label : `${f.label} (optional)`;
  if (f.type === "select")
    return (
      <SelectField label={label} name={f.name} value={value} error={error} required={f.required} placeholder="Choose…"
        options={(f.options ?? []).map((o) => ({ value: o, label: optionLabel(o) }))} onChange={(e) => onChange(e.target.value)} />
    );
  if (f.type === "textarea")
    return <TextAreaField label={label} name={f.name} value={value} error={error} required={f.required} maxLength={2000} onChange={(e) => onChange(e.target.value)} />;
  return (
    <TextField label={label} name={f.name} value={value} error={error} required={f.required}
      type={f.type === "date" ? "date" : f.type === "number" ? "number" : "text"} maxLength={f.type === "text" ? 200 : undefined}
      onChange={(e) => onChange(e.target.value)} />
  );
}

function LeaveBalances({ employeeId }: { employeeId: number }) {
  const q = useQuery({ queryKey: ["leave", employeeId], queryFn: () => api.leave(employeeId) });
  if (!q.data) return null;
  return (
    <p className="t-small text-muted">
      You have {q.data.map((b) => `${Number(b.remaining_days)} ${b.leave_type}`).join(", ")} days left this year. Requests still waiting for approval count against these.
    </p>
  );
}

function RequestForm({ def }: { def: Definition }) {
  const { user } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [values, setValues] = useState<Record<string, string>>({});
  const [fieldError, setFieldError] = useState<{ field?: string; message: string } | null>(null);
  // One key per form instance: a double click or a retried request cannot create two requests.
  const idem = useRef(newIdempotencyKey());
  const submit = useMutation({
    mutationFn: () => {
      const payload = Object.fromEntries(Object.entries(values).filter(([, v]) => v !== ""));
      return api.submitRequest(def.key, payload, idem.current);
    },
    onSuccess: (inst) => {
      qc.invalidateQueries({ queryKey: ["requests"] });
      qc.invalidateQueries({ queryKey: ["summary"] });
      toast({ tone: "success", title: "Request sent", body: inst.current_task ? `It is now with: ${inst.current_task}.` : undefined });
      navigate(`/requests/${inst.id}`, { replace: true });
    },
    onError: (e) => {
      idem.current = newIdempotencyKey(); // the server rejected it: a corrected resubmission is a new request
      setFieldError(e instanceof ApiError ? { field: e.field, message: e.message } : { message: "The request could not be sent." });
    },
  });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    setFieldError(null);
    submit.mutate();
  };
  const general = fieldError && !def.fields.some((f) => f.name === fieldError.field) ? fieldError.message : null;
  return (
    <form onSubmit={onSubmit} noValidate className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_300px]">
      <Panel title="Your request">
        <div className="flex flex-col gap-4">
          {def.category === "leave" && user?.employee_id && <LeaveBalances employeeId={user.employee_id} />}
          {def.fields.map((f) => (
            <DynamicField key={f.name} f={f} value={values[f.name] ?? ""} error={fieldError?.field === f.name ? fieldError.message : undefined}
              onChange={(v) => setValues((s) => ({ ...s, [f.name]: v }))} />
          ))}
          {general && <p role="alert" className="t-small text-danger">{general}</p>}
          <div className="flex gap-2 pt-2">
            <Button type="submit" loading={submit.isPending}>Send request</Button>
            <Button type="button" variant="secondary" onClick={() => navigate("/requests/new")}>Back</Button>
          </div>
        </div>
      </Panel>
      <Panel title="Who decides">
        <ol className="flex flex-col gap-3">
          {def.steps.map((s) => (
            <li key={s.position} className="grid grid-cols-[1.5rem_1fr] gap-2">
              <span className="t-small tabular text-subtle">{s.position}.</span>
              <span>
                <span className="block t-small font-[560]">{s.name}</span>
                <span className="block t-small text-muted">{ASSIGNEE_LABEL[s.assignee] ?? s.assignee}</span>
              </span>
            </li>
          ))}
          {def.fulfilment_name && (
            <li className="grid grid-cols-[1.5rem_1fr] gap-2">
              <span className="t-small tabular text-subtle">{def.steps.length + 1}.</span>
              <span>
                <span className="block t-small font-[560]">{def.fulfilment_name}</span>
                <span className="block t-small text-muted">After approval, {ASSIGNEE_LABEL[def.fulfilment_group ?? ""]?.toLowerCase() ?? "the People team"}</span>
              </span>
            </li>
          )}
        </ol>
        <p className="mt-4 t-small text-muted">You get a notification at every decision.</p>
      </Panel>
    </form>
  );
}

export function NewRequestPage() {
  const { key } = useParams();
  const q = useQuery({ queryKey: ["definitions"], queryFn: api.definitions });
  const def = useMemo(() => q.data?.find((d) => d.key === key), [q.data, key]);
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  return (
    <div className="flex flex-col gap-6">
      <Link to={key ? "/requests/new" : "/requests"} className="inline-flex w-fit items-center gap-1.5 t-small text-muted hover:text-ink">
        <ArrowLeft aria-hidden className="size-3.5" /> {key ? "All request types" : "My requests"}
      </Link>
      {key && !def ? (
        <ErrorState error={new ApiError(404, "not_found", "This request type does not exist or has been retired.")} />
      ) : def ? (
        <>
          <PageHeader title={def.name} description={def.description} />
          <RequestForm def={def} />
        </>
      ) : (
        <>
          <PageHeader title="New request" description="Choose what you need. The form and the approval route come from the request type set up by HR." />
          <DefinitionPicker defs={q.data} />
        </>
      )}
    </div>
  );
}
