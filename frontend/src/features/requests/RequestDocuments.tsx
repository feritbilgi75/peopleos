import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Paperclip } from "lucide-react";
import { ApiError, type InstanceDetail } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { SelectField } from "@/components/ui/Fields";
import { Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { DOCUMENT_ACCEPT, DOCUMENT_KINDS, documentProblem, documentsApi, type RequestDocument } from "./documentsApi";
import { formatDateTime } from "./labels";

/** Every reading starts as a suggestion from keyword rules; the pill always says which. */
export const REVIEW_STATUS: Record<string, { label: string; tone: Tone }> = {
  suggested: { label: "Suggested, not verified", tone: "warning" },
  confirmed: { label: "Verified by an approver", tone: "success" },
  corrected: { label: "Corrected by an approver", tone: "info" },
};

const size = (n: number) => (n < 1024 ? `${n} bytes` : `${Math.max(1, Math.round(n / 1024))} KB`);

function AttachForm({ instanceId }: { instanceId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const upload = useMutation({
    mutationFn: (f: File) => documentsApi.upload(instanceId, f),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["request-documents", instanceId] });
      toast({ tone: "success", title: "Document attached", body: "PeopleOS suggested what it is. An approver checks the reading." });
      setFile(null);
      setInputKey((k) => k + 1);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The file could not be attached."),
  });
  return (
    <form
      noValidate
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        const problem = documentProblem(file);
        setError(problem);
        if (!problem && file) upload.mutate(file);
      }}
    >
      <label htmlFor="request-document" className="t-small font-[550] text-ink">Attach a document</label>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <input
          key={inputKey}
          id="request-document"
          type="file"
          accept={DOCUMENT_ACCEPT}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "request-document-error" : "request-document-hint"}
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setError(null);
          }}
          className="w-full min-w-0 rounded-md border border-line-strong bg-surface p-2 t-small file:mr-3 file:rounded-sm file:border-0 file:bg-sunken file:px-3 file:py-1.5 file:t-small file:font-[550] file:text-ink"
        />
        <Button type="submit" variant="secondary" loading={upload.isPending} className="shrink-0">
          <Paperclip aria-hidden className="size-4" /> Attach
        </Button>
      </div>
      {error ? (
        <p id="request-document-error" role="alert" className="t-small text-danger">{error}</p>
      ) : (
        <p id="request-document-hint" className="t-small text-muted">
          A .txt, .csv or text-based .pdf file, up to 2 MB and 20 pages. Scanned PDFs without selectable text, password-protected PDFs and PDFs with scripts or links are refused (there is no OCR). PeopleOS suggests what kind of document it is and picks out dates and amounts with fixed rules; an approver checks them.
        </p>
      )}
    </form>
  );
}

function ReviewForm({ doc, onDone }: { doc: RequestDocument; onDone: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [kind, setKind] = useState(doc.kind as (typeof DOCUMENT_KINDS)[number]["value"]);
  const [values, setValues] = useState(() => doc.fields.map((f) => ({ name: f.name, label: f.label, value: f.value })));
  const review = useMutation({
    mutationFn: () => documentsApi.review(doc.id, { kind, fields: values.map(({ name, value }) => ({ name, value })) }),
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: ["request-documents"] });
      toast({ tone: "success", title: saved.review_status === "confirmed" ? "Reading confirmed" : "Corrections saved" });
      onDone();
    },
  });
  return (
    <form
      className="enter flex flex-col gap-3 border-t border-line pt-3"
      onSubmit={(e) => {
        e.preventDefault();
        review.mutate();
      }}
    >
      <SelectField label="Kind of document" value={kind} options={DOCUMENT_KINDS} onChange={(e) => setKind(e.target.value as typeof kind)} />
      {values.map((f, i) => (
        <TextField
          key={f.name}
          label={f.label}
          value={f.value}
          maxLength={80}
          onChange={(e) => setValues((vs) => vs.map((v, j) => (j === i ? { ...v, value: e.target.value } : v)))}
        />
      ))}
      {review.isError && (
        <p role="alert" className="t-small text-danger">{review.error instanceof ApiError ? review.error.message : "Not saved."}</p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" loading={review.isPending}>Save reading</Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

function DocumentItem({ doc, canReview }: { doc: RequestDocument; canReview: boolean }) {
  const toast = useToast();
  const [reviewing, setReviewing] = useState(false);
  const status = REVIEW_STATUS[doc.review_status] ?? { label: doc.review_status, tone: "neutral" as const };
  return (
    <li className="enter flex flex-col gap-3 rounded-md border border-line p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="t-body font-[560] break-words">{doc.filename}</p>
          <p className="t-small text-muted">
            {size(doc.size_bytes)}, added by {doc.uploaded_by} on {formatDateTime(doc.uploaded_at)}
          </p>
        </div>
        <StatusPill tone={status.tone}>{status.label}</StatusPill>
      </div>
      <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-[180px_1fr]">
        <div className="contents">
          <dt className="t-small text-muted">Kind</dt>
          <dd className="t-body">{doc.kind_label}</dd>
        </div>
        {doc.fields.map((f) => (
          <div key={f.name} className="contents">
            <dt className="t-small text-muted">{f.label}</dt>
            <dd className="t-body tabular break-words">{f.value}</dd>
          </div>
        ))}
      </dl>
      {doc.fields.length === 0 && <p className="t-small text-muted">No dates, amounts or reference numbers were found.</p>}
      <p className="t-small text-muted">
        {doc.review_status === "suggested"
          ? doc.matched_keywords.length
            ? `Read by keyword rules, not checked by a person. Matched: ${doc.matched_keywords.join(", ")}.`
            : "Read by keyword rules, not checked by a person. No keywords matched."
          : `Checked by ${doc.reviewed_by ?? "an approver"}${doc.reviewed_at ? ` on ${formatDateTime(doc.reviewed_at)}` : ""}.`}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="ghost"
          onClick={() =>
            documentsApi.download(doc).catch((e: unknown) =>
              toast({ tone: "error", title: "Download failed", body: e instanceof ApiError ? e.message : undefined }),
            )
          }
        >
          <Download aria-hidden className="size-4" /> Download
        </Button>
        {canReview && !reviewing && (
          <Button size="sm" variant="secondary" onClick={() => setReviewing(true)}>
            {doc.review_status === "suggested" ? "Check reading" : "Change reading"}
          </Button>
        )}
      </div>
      {reviewing && <ReviewForm doc={doc} onDone={() => setReviewing(false)} />}
    </li>
  );
}

/** Documents panel on a request: attach (requester), read and verify (approvers, HR). */
export function RequestDocuments({ d }: { d: InstanceDetail }) {
  const id = d.instance.id;
  const q = useQuery({ queryKey: ["request-documents", id], queryFn: () => documentsApi.list(id), enabled: d.can_view_documents });
  if (!d.can_view_documents) return null;
  return (
    <Panel title="Documents" description="Files attached to this request. Only the requester, its approvers and the People team see them.">
      <div className="flex flex-col gap-4">
        {q.isPending && <Skeleton className="h-24 w-full" />}
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data && q.data.length === 0 && <p className="t-small text-muted">No documents attached.</p>}
        {q.data && q.data.length > 0 && (
          <ul className="flex flex-col gap-3">
            {q.data.map((doc) => (
              <DocumentItem key={doc.id} doc={doc} canReview={d.can_review_documents} />
            ))}
          </ul>
        )}
        {d.can_add_documents && <AttachForm instanceId={id} />}
      </div>
    </Panel>
  );
}
