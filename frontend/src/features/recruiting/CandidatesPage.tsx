import { useDeferredValue, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { recruitingApi, type CandidateRow, type CandidateSource } from "@/services/talent/recruiting";
import { FormMessage, SOURCE_LABEL, STAGE, Status, errorField, errorText, formatDate } from "./shared";

const LIMIT = 25;

function NewCandidateDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [source, setSource] = useState<CandidateSource>("job_board");
  const create = useMutation({
    mutationFn: () => recruitingApi.createCandidate({ display_name: name.trim(), email: email.trim(), source }),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["recruiting", "candidates"] });
      toast({ tone: "success", title: "Candidate added", body: c.display_name });
      onOpenChange(false);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim().length >= 2 && email.includes("@")) create.mutate();
  };
  const field = errorField(create.error);
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add a candidate"
      description="A candidate is a person outside the company. They do not get an account."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="new-candidate" loading={create.isPending} disabled={name.trim().length < 2 || !email.includes("@")}>Add candidate</Button>
        </>
      }
    >
      <form id="new-candidate" onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <TextField label="Full name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} error={field === "display_name" ? errorText(create.error) : undefined} />
        <TextField label="E-mail address" type="email" value={email} onChange={(e) => setEmail(e.target.value)} hint="Each e-mail address can belong to one candidate." />
        <SelectField label="Where did they come from?" value={source} onChange={(e) => setSource(e.target.value as CandidateSource)} options={Object.entries(SOURCE_LABEL).map(([value, label]) => ({ value, label }))} />
        {create.isError && field !== "display_name" && <FormMessage>{errorText(create.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

function CandidateSheet({ id, onClose }: { id: number | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["recruiting", "candidate", id], queryFn: () => recruitingApi.candidate(id as number), enabled: id !== null });
  return (
    <Dialog side open={id !== null} onOpenChange={(o) => !o && onClose()} title={q.data?.candidate.display_name ?? "Candidate"} description="Applications across requisitions.">
      {q.isPending && <Skeleton className="h-32 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && (
        <div className="enter flex flex-col gap-4">
          <dl className="grid gap-3 sm:grid-cols-2">
            <div><dt className="t-small text-muted">E-mail</dt><dd className="t-body break-all">{q.data.candidate.email ?? "Hidden"}</dd></div>
            <div><dt className="t-small text-muted">Source</dt><dd className="t-body">{SOURCE_LABEL[q.data.candidate.source] ?? q.data.candidate.source}</dd></div>
          </dl>
          {q.data.applications.length === 0 ? (
            <p className="t-body text-muted">This candidate has not applied to a requisition yet.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-line rounded-md border border-line" aria-label="Applications">
              {q.data.applications.map((a) => (
                <li key={a.application_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                  <div className="min-w-0">
                    <Link to={`/recruiting/applications/${a.application_id}`} className="t-body font-[560] text-accent hover:underline">{a.requisition_title}</Link>
                    <p className="t-small text-muted">Applied {formatDate(a.applied_at)}</p>
                  </div>
                  <Status map={STAGE} value={a.stage} />
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Dialog>
  );
}

/** /recruiting/candidates (HR only): everyone who applied anywhere, searchable. */
export function CandidatesPage() {
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [viewing, setViewing] = useState<number | null>(null);
  const deferred = useDeferredValue(search.trim());
  const q = useQuery({
    queryKey: ["recruiting", "candidates", deferred, offset],
    queryFn: () => recruitingApi.candidates({ q: deferred || undefined, limit: LIMIT, offset }),
    placeholderData: (previous) => previous,
  });

  const columns: Column<CandidateRow>[] = [
    {
      key: "name",
      header: "Name",
      cell: (c) => (
        <button type="button" className="text-left font-[560] text-accent hover:underline" onClick={() => setViewing(c.id)}>
          {c.display_name}
        </button>
      ),
    },
    { key: "email", header: "E-mail", hideOnMobile: true, cell: (c) => <span className="break-all">{c.email}</span> },
    { key: "source", header: "Source", hideOnMobile: true, cell: (c) => SOURCE_LABEL[c.source] ?? c.source },
    { key: "apps", header: "Applications", className: "tabular", cell: (c) => c.applications },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Candidates"
        description="Everyone who applied to a requisition. Candidates are people outside the company, so they have no account."
        actions={<Button onClick={() => setAdding(true)}><Plus aria-hidden className="size-4" />Add a candidate</Button>}
      />
      <TextField label="Search candidates" value={search} onChange={(e) => { setSearch(e.target.value); setOffset(0); }} placeholder="Type a name or e-mail address" className="max-w-md" autoComplete="off" />
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <div className="enter">
          <DataTable caption="Candidates" columns={columns} rows={q.data?.items} loading={q.isPending} rowKey={(c) => c.id} emptyText={deferred ? "No candidate matches this search." : "No candidates yet. Add one to start a pipeline."} />
          {q.data && q.data.total > LIMIT && <Pagination total={q.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
        </div>
      )}
      <NewCandidateDialog key={adding ? "n-open" : "n-closed"} open={adding} onOpenChange={setAdding} />
      <CandidateSheet id={viewing} onClose={() => setViewing(null)} />
    </div>
  );
}
