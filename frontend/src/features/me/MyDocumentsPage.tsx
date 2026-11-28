import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileText, Trash2, Upload } from "lucide-react";
import { essApi, type EssDocument } from "@/services/hr/ess";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { AlertList } from "./MyHrParts";
import { UploadDialog } from "./UploadDialog";
import { DOCUMENT_CATEGORY, Section, TOUCH, day, errorText, sizeLabel, stagger } from "./shared";

function DocumentRow({ doc, i, busy, onDownload, onDelete }: { doc: EssDocument; i: number; busy: boolean; onDownload: () => void; onDelete: () => void }) {
  return (
    <li className="enter flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between" style={stagger(i)}>
      <div className="flex min-w-0 items-start gap-3">
        <FileText aria-hidden className="mt-0.5 size-5 shrink-0 text-subtle" />
        <div className="min-w-0">
          <p className="t-body font-[560] break-words">{doc.title}</p>
          <p className="t-small text-muted">
            {sizeLabel(doc.size_bytes)}, added {day(doc.uploaded_at)} by {doc.uploaded_by_me ? "you" : "HR"}
          </p>
          <p className="mt-1 flex flex-wrap items-center gap-2">
            <StatusPill tone="neutral">{DOCUMENT_CATEGORY[doc.category] ?? doc.category}</StatusPill>
          </p>
        </div>
      </div>
      <div className="flex gap-2 max-sm:flex-col">
        <Button variant="secondary" size="sm" loading={busy} onClick={onDownload} aria-label={`Download ${doc.title}`} className="min-h-[44px] sm:min-h-8">
          <Download aria-hidden className="size-4" />
          Download
        </Button>
        {doc.can_delete && (
          <Button variant="ghost" size="sm" onClick={onDelete} aria-label={`Delete ${doc.title}`} className="min-h-[44px] sm:min-h-8">
            <Trash2 aria-hidden className="size-4" />
            Delete
          </Button>
        )}
      </div>
    </li>
  );
}

export function MyDocumentsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState<EssDocument | null>(null);
  const [downloading, setDownloading] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["ess", "documents"], queryFn: essApi.documents, retry: false });
  const me = useQuery({ queryKey: ["ess", "me"], queryFn: essApi.me, retry: false });
  const certificateAlerts = (me.data?.alerts ?? []).filter((a) => a.kind.startsWith("qualification_"));
  const remove = useMutation({
    mutationFn: (id: number) => essApi.deleteDocument(id),
    onSuccess: async () => {
      setDeleting(null);
      toast({ tone: "success", title: "Document deleted" });
      await qc.invalidateQueries({ queryKey: ["ess", "documents"] });
    },
    onError: (e) => {
      setDeleting(null);
      toast({ tone: "error", title: "Document not deleted", body: errorText(e) });
    },
  });
  const download = async (doc: EssDocument) => {
    setDownloading(doc.id);
    try {
      await essApi.downloadDocument(doc);
    } catch (e) {
      toast({ tone: "error", title: "Download failed", body: errorText(e) });
    } finally {
      setDownloading(null);
    }
  };
  return (
    <div className={`flex flex-col gap-6 ${TOUCH}`}>
      <PageHeader
        title="My documents"
        description="Files in your employee file that you may see. Add a certificate or another document of your own."
        actions={
          <Button onClick={() => setUploading(true)} className="min-h-[44px] sm:min-h-9">
            <Upload aria-hidden className="size-4" />
            Upload a document
          </Button>
        }
      />
      {certificateAlerts.length > 0 && (
        <Section id="docs-alerts" title="Certificates that need attention" index={0}>
          <AlertList alerts={certificateAlerts} />
        </Section>
      )}
      <Section id="docs-list" title="Your files" description="PDF, PNG or JPEG, up to 2 MB each. HR adds your contract and ID copy." index={1}>
        {q.isPending && (
          <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading your documents">
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </div>
        )}
        {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
        {q.data && q.data.length === 0 && (
          <EmptyState title="No documents yet" action={<Button size="sm" onClick={() => setUploading(true)} className="min-h-[44px] sm:min-h-8">Upload your first document</Button>}>
            Certificates you add here are visible to you and to HR.
          </EmptyState>
        )}
        {q.data && q.data.length > 0 && (
          <ul className="divide-y divide-line rounded-md border border-line bg-surface px-4">
            {q.data.map((d, i) => (
              <DocumentRow key={d.id} doc={d} i={i} busy={downloading === d.id} onDownload={() => void download(d)} onDelete={() => setDeleting(d)} />
            ))}
          </ul>
        )}
      </Section>
      {uploading && <UploadDialog onClose={() => setUploading(false)} />}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Delete this document?"
        body={deleting ? `"${deleting.title}" is removed from your file. HR keeps the audit record that you added it.` : ""}
        confirmLabel="Delete document"
        destructive
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
      />
    </div>
  );
}
