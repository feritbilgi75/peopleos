import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Download, Upload } from "lucide-react";
import { hrisApi, type DocumentUpload, type EmployeeDocument } from "@/services/hr/hris";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { EmptyState, ErrorState } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { FormDialog } from "../FormDialog";
import { DOCUMENT_CATEGORY, DOCUMENT_VISIBILITY, day, label, options, sizeLabel } from "../format";
import { toProblem } from "../problem";
import { useEmployeeMutation, useServerProblem } from "../useEmployeeMutation";
import type { TabContext } from "./types";

const MAX_BYTES = 2 * 1024 * 1024;
const ACCEPT = ".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg";

/** Checked in the browser first for a quick answer; the server checks the real content again. */
function fileProblem(file: File | null): string | null {
  if (!file) return "Choose a file to upload.";
  if (!/\.(pdf|png|jpe?g)$/i.test(file.name)) return "Only PDF, PNG and JPEG files are accepted.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_BYTES) return "That file is larger than 2 MB.";
  return null;
}

const schema = z.object({
  category: z.string().refine((v) => v in DOCUMENT_CATEGORY, "Choose a category."),
  title: z.string().trim().min(1, "Enter a title.").max(160, "Use 160 characters or fewer."),
  visibility: z.string().refine((v) => v in DOCUMENT_VISIBILITY, "Choose who can see it."),
});
type Values = z.infer<typeof schema>;
const FIELDS = Object.keys(schema.shape);

function UploadDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const { register, handleSubmit, getValues, setValue, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { category: "", title: "", visibility: "employee" },
  });
  const problems = useServerProblem<Values>(setError, FIELDS);
  const upload = useEmployeeMutation(id, (input: DocumentUpload) => hrisApi.uploadDocument(id, input), {
    success: "Document uploaded",
    onDone: onClose,
    onProblem: (p) => (p.field === "file" ? setFileError(p.message) : problems.apply(p)),
  });

  const submit = handleSubmit((v) => {
    problems.clear();
    if (fileProblem(file) || !file) return;
    upload.mutate({ file, category: v.category, title: v.title, visibility: v.visibility });
  });

  return (
    <FormDialog
      formId="upload-document"
      title="Upload document"
      description="PDF, PNG or JPEG, up to 2 MB."
      submitLabel="Upload"
      busy={upload.isPending}
      onOpenChange={(o) => !o && !upload.isPending && onClose()}
      onSubmit={(e) => {
        // The file is not a form value, so check it even when another field is also wrong.
        setFileError(fileProblem(file));
        return submit(e);
      }}
      general={problems.general}
    >
      <div className="flex flex-col gap-1.5">
        <label htmlFor="document-file" className="t-small font-[550] text-ink">File</label>
        <input
          id="document-file"
          type="file"
          accept={ACCEPT}
          aria-invalid={fileError ? true : undefined}
          aria-describedby={fileError ? "document-file-error" : undefined}
          onChange={(e) => {
            const picked = e.target.files?.[0] ?? null;
            setFile(picked);
            setFileError(null);
            // Offer the file name as a title, unless the person has typed one.
            if (picked && !getValues("title")) setValue("title", picked.name.replace(/\.[^.]+$/, ""));
          }}
          className="w-full rounded-md border border-line-strong bg-surface p-2 t-small file:mr-3 file:rounded-sm file:border-0 file:bg-sunken file:px-3 file:py-1.5 file:t-small file:font-[550] file:text-ink"
        />
        {fileError && <p id="document-file-error" role="alert" className="t-small text-danger">{fileError}</p>}
      </div>
      <SelectField label="Category" placeholder="Choose a category" options={options(DOCUMENT_CATEGORY)} error={errors.category?.message} {...register("category")} />
      <TextField label="Title" autoComplete="off" error={errors.title?.message} {...register("title")} />
      <SelectField
        label="Who can see it"
        options={options(DOCUMENT_VISIBILITY)}
        hint="Choose HR only for documents the person should not see."
        error={errors.visibility?.message}
        {...register("visibility")}
      />
    </FormDialog>
  );
}

export function DocumentsTab({ id, canManageDocuments, isHr }: TabContext) {
  const toast = useToast();
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState<EmployeeDocument | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["hris", id, "documents"], queryFn: () => hrisApi.documents(id), retry: false });
  const remove = useEmployeeMutation(id, (did: number) => hrisApi.deleteDocument(id, did), {
    success: "Document deleted",
    onDone: () => setDeleting(null),
    onProblem: (p) => setDeleteError(p.message),
  });

  const download = async (doc: EmployeeDocument) => {
    setDownloading(doc.id);
    try {
      await hrisApi.downloadDocument(id, doc);
    } catch (e) {
      toast({ tone: "error", title: "The download failed", body: toProblem(e).message });
    } finally {
      setDownloading(null);
    }
  };

  const visibilityPill = (d: EmployeeDocument) => (
    <StatusPill tone={d.visibility === "hr_only" ? "warning" : "neutral"}>{label(DOCUMENT_VISIBILITY, d.visibility)}</StatusPill>
  );

  const columns: Column<EmployeeDocument>[] = [
    {
      key: "title",
      header: "Title",
      cell: (d) => (
        <div className="min-w-0">
          <span className="font-[560]">{d.title}</span>
          <p className="break-all t-small text-muted">{d.filename}</p>
          {isHr && <div className="mt-1 md:hidden">{visibilityPill(d)}</div>}
        </div>
      ),
    },
    { key: "category", header: "Category", cell: (d) => label(DOCUMENT_CATEGORY, d.category), hideOnMobile: true },
    ...(isHr ? [{ key: "visibility", header: "Visibility", cell: visibilityPill, hideOnMobile: true } satisfies Column<EmployeeDocument>] : []),
    { key: "size", header: "Size", cell: (d) => <span className="tabular">{sizeLabel(d.size_bytes)}</span>, hideOnMobile: true },
    { key: "uploaded", header: "Uploaded", cell: (d) => <span className="tabular">{day(d.uploaded_at)}</span>, hideOnMobile: true },
    {
      key: "actions",
      header: "Actions",
      className: "text-right",
      cell: (d) => (
        <div className="flex justify-end gap-1">
          <Button variant="secondary" size="sm" loading={downloading === d.id} aria-label={`Download ${d.title}`} onClick={() => download(d)}>
            <Download aria-hidden className="size-3.5" /> Download
          </Button>
          {canManageDocuments && (
            <Button variant="ghost" size="sm" aria-label={`Delete ${d.title}`} onClick={() => { setDeleteError(null); setDeleting(d); }}>
              Delete
            </Button>
          )}
        </div>
      ),
    },
  ];

  return (
    <section aria-label="Documents">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3">
        <h2 className="t-heading">Documents</h2>
        {canManageDocuments && (
          <Button variant="secondary" size="sm" onClick={() => setUploading(true)}>
            <Upload aria-hidden className="size-3.5" /> Upload document
          </Button>
        )}
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : q.data?.length === 0 ? (
        <EmptyState title="No documents on file">
          {canManageDocuments ? "Use Upload document to add a contract, certificate or other paper." : "HR adds contracts and other papers to this file."}
        </EmptyState>
      ) : (
        <DataTable caption="Documents" columns={columns} rows={q.data} rowKey={(d) => d.id} loading={q.isPending} />
      )}
      {uploading && <UploadDialog id={id} onClose={() => setUploading(false)} />}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Delete this document?"
        body={
          <>
            <p>{deleting ? `"${deleting.title}" will no longer be listed on this file.` : ""}</p>
            {deleteError && <p role="alert" className="mt-2 text-danger">{deleteError}</p>}
          </>
        }
        confirmLabel="Delete"
        destructive
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
      />
    </section>
  );
}
