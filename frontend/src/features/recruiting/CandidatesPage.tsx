import { useDeferredValue, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog, Dialog } from "@/components/ui/Dialog";
import { Segmented, SelectField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { request } from "@/services/api";
import {
  RECRUITING_BASE,
  recruitingApi,
  type CandidateDetail,
  type CandidatePage,
  type CandidateRow,
  type CandidateSource,
} from "@/services/talent/recruiting";
import { FormMessage, SOURCE_LABEL, STAGE, Status, errorField, errorText, formatDate } from "./shared";

const LIMIT = 25;

type View = "all" | "retention";

/** The candidate list with the retention filter, and the erasure route (FR-ATS-009). */
const candidateData = {
  list: (query: { q?: string; limit: number; offset: number; retention?: "ended" }) =>
    request<CandidatePage>("GET", `${RECRUITING_BASE}/candidates`, { query }),
  erase: (id: number) => request<CandidateDetail>("POST", `${RECRUITING_BASE}/candidates/${id}/erase`),
};

const ERASE_BLOCKED: Record<string, string> = {
  candidate_hired: "This person was hired. Their data now belongs to the employee record, so it cannot be erased here.",
  candidate_in_progress: "An application is still in progress. Reject it or mark it withdrawn before you erase the data.",
  already_erased: "The personal data of this candidate was erased.",
};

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

/** Erase a candidate's personal data, after a confirmation that says it cannot be undone. */
function EraseSection({ detail }: { detail: CandidateDetail }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const erase = useMutation({
    mutationFn: () => candidateData.erase(detail.candidate.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["recruiting"] });
      toast({ tone: "success", title: "Candidate data erased", body: "Name, e-mail, CV text and notes are gone. The pipeline counts stay." });
      setConfirming(false);
    },
    onError: (e) => {
      setConfirming(false);
      toast({ tone: "error", title: "Could not erase the data", body: errorText(e) });
    },
  });
  const blocked = detail.erase_blocked_reason ? ERASE_BLOCKED[detail.erase_blocked_reason] : undefined;
  if (!detail.can_erase && !blocked) return null;
  return (
    <section aria-label="Personal data" className="enter flex flex-col gap-2 border-t border-line pt-4">
      <h3 className="t-body font-[600]">Personal data</h3>
      {detail.can_erase ? (
        <>
          <p className="t-small text-muted measure">
            Erase the name, e-mail address, CV text, stage reasons and interview notes of this candidate. Stages, dates and scores stay, so the pipeline counts do not change.
          </p>
          <div>
            <Button variant="danger" size="sm" onClick={() => setConfirming(true)}>Erase personal data</Button>
          </div>
        </>
      ) : (
        <p className="t-small text-muted measure">{blocked}</p>
      )}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Erase this candidate's personal data?"
        destructive
        busy={erase.isPending}
        confirmLabel="Erase for good"
        onConfirm={() => erase.mutate()}
        body={
          <div className="flex flex-col gap-2">
            <p>
              <strong className="font-[600] text-ink">This cannot be undone.</strong> The name and e-mail address are replaced. The CV text, stage reasons, decision reasons and interview notes are emptied.
            </p>
            <p>Stages, dates, sources and scores stay, so pipeline counts and time to hire do not change.</p>
          </div>
        }
      />
    </section>
  );
}

function CandidateSheet({ id, onClose }: { id: number | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["recruiting", "candidate", id], queryFn: () => recruitingApi.candidate(id as number), enabled: id !== null });
  const erased = q.data?.candidate.erased ?? false;
  return (
    <Dialog side open={id !== null} onOpenChange={(o) => !o && onClose()} title={q.data?.candidate.display_name ?? "Candidate"} description="Applications across requisitions.">
      {q.isPending && <Skeleton className="h-32 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && (
        <div className="enter flex flex-col gap-4">
          <dl className="grid gap-3 sm:grid-cols-2">
            <div><dt className="t-small text-muted">E-mail</dt><dd className="t-body break-all">{erased ? "Erased" : (q.data.candidate.email ?? "Hidden")}</dd></div>
            <div><dt className="t-small text-muted">Source</dt><dd className="t-body">{SOURCE_LABEL[q.data.candidate.source] ?? q.data.candidate.source}</dd></div>
            {!erased && (
              <div><dt className="t-small text-muted">Keep data until</dt><dd className="t-body tabular">{q.data.candidate.retain_until ? formatDate(q.data.candidate.retain_until) : "No date set"}</dd></div>
            )}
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
          <EraseSection detail={q.data} />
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
  const [view, setView] = useState<View>("all");
  const deferred = useDeferredValue(search.trim());
  const q = useQuery({
    queryKey: ["recruiting", "candidates", view, deferred, offset],
    queryFn: () =>
      candidateData.list({ q: deferred || undefined, limit: LIMIT, offset, retention: view === "retention" ? "ended" : undefined }),
    placeholderData: (previous) => previous,
  });

  const columns: Column<CandidateRow>[] = [
    {
      key: "name",
      header: "Name",
      cell: (c) => (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="text-left font-[560] text-accent hover:underline" onClick={() => setViewing(c.id)}>
            {c.display_name}
          </button>
          {c.erased && <StatusPill tone="neutral">Data erased</StatusPill>}
        </div>
      ),
    },
    { key: "email", header: "E-mail", hideOnMobile: true, cell: (c) => <span className="break-all">{c.erased ? "Erased" : c.email}</span> },
    { key: "source", header: "Source", hideOnMobile: true, cell: (c) => SOURCE_LABEL[c.source] ?? c.source },
    { key: "apps", header: "Applications", className: "tabular", cell: (c) => c.applications },
    { key: "keep", header: "Keep until", hideOnMobile: true, cell: (c) => <span className="tabular">{c.retain_until && !c.erased ? formatDate(c.retain_until) : ""}</span> },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Candidates"
        description="Everyone who applied to a requisition. Candidates are people outside the company, so they have no account."
        actions={<Button onClick={() => setAdding(true)}><Plus aria-hidden className="size-4" />Add a candidate</Button>}
      />
      <Segmented
        label="Candidate views"
        value={view}
        onChange={(v) => { setView(v); setOffset(0); }}
        options={[
          { value: "all", label: "All candidates" },
          { value: "retention", label: "Keep-until date passed" },
        ]}
      />
      {view === "retention" && (
        <p className="enter t-small text-muted measure">
          Candidates whose keep-until date has passed and whose data is not erased yet. Open one to erase the personal data. A hired person or an application still in progress cannot be erased.
        </p>
      )}
      <TextField label="Search candidates" value={search} onChange={(e) => { setSearch(e.target.value); setOffset(0); }} placeholder="Type a name or e-mail address" className="max-w-md" autoComplete="off" />
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <div className="enter">
          <DataTable
            caption="Candidates"
            columns={columns}
            rows={q.data?.items}
            loading={q.isPending}
            rowKey={(c) => c.id}
            emptyText={deferred ? "No candidate matches this search." : view === "retention" ? "No candidate is past the keep-until date." : "No candidates yet. Add one to start a pipeline."}
          />
          {q.data && q.data.total > LIMIT && <Pagination total={q.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
        </div>
      )}
      <NewCandidateDialog key={adding ? "n-open" : "n-closed"} open={adding} onOpenChange={setAdding} />
      <CandidateSheet id={viewing} onClose={() => setViewing(null)} />
    </div>
  );
}
