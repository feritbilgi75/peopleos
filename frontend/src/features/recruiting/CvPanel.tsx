import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, FileText, Pencil, Trash2, Upload } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { TextAreaField } from "@/components/ui/Fields";
import { Panel } from "@/components/ui/Page";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import type { Application } from "@/services/talent/recruiting";
import { CV_ACCEPT, MAX_CV_TEXT, cvApi, cvProblem, fileSize } from "./cvApi";
import { FormMessage, errorText, formatDateTime } from "./shared";

/*
 * Motion: every part that appears here (the file card, a refusal, the editor, the
 * "screen again" note) uses the shared `.enter` entrance from styles/motion.css, which is
 * the "soft, quick" spring (mass 1, 2.24 Hz, zeta 0.975) sampled by Feel. No timing here.
 */

function UploadForm({ appId, hasFile, onDone }: { appId: number; hasFile: boolean; onDone: (a: Application) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const upload = useMutation({
    mutationFn: (f: File) => cvApi.upload(appId, f),
    onSuccess: (a) => {
      setFile(null);
      setInputKey((k) => k + 1);
      onDone(a);
    },
    onError: (e) => setProblem(errorText(e)),
  });
  const inputId = `cv-file-${appId}`;
  return (
    <form
      noValidate
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        const p = cvProblem(file);
        setProblem(p);
        if (!p && file) upload.mutate(file);
      }}
    >
      <label htmlFor={inputId} className="t-small font-[550] text-ink">{hasFile ? "Replace the CV file" : "Upload a CV file"}</label>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <input
          key={inputKey}
          id={inputId}
          type="file"
          accept={CV_ACCEPT}
          aria-invalid={problem ? true : undefined}
          aria-describedby={problem ? `${inputId}-error` : `${inputId}-hint`}
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setProblem(null);
          }}
          className="w-full min-w-0 rounded-md border border-line-strong bg-surface p-2 t-small file:mr-3 file:rounded-sm file:border-0 file:bg-sunken file:px-3 file:py-1.5 file:t-small file:font-[550] file:text-ink"
        />
        <Button type="submit" variant="secondary" loading={upload.isPending} className="shrink-0">
          <Upload aria-hidden className="size-4" /> Upload
        </Button>
      </div>
      {problem ? (
        <p id={`${inputId}-error`} role="alert" className="enter t-small text-danger">{problem}</p>
      ) : (
        <p id={`${inputId}-hint`} className="t-small text-muted measure">
          A .txt or text-based .pdf file, up to 2 MB and 20 pages. Scanned PDFs without selectable text, password-protected PDFs and PDFs with scripts or links are refused (there is no OCR). The text read from the file replaces the CV text below.
        </p>
      )}
    </form>
  );
}

function TextEditor({ app, onDone, onCancel }: { app: Application; onDone: (a: Application) => void; onCancel: () => void }) {
  const [text, setText] = useState(app.cv_text);
  const save = useMutation({ mutationFn: () => cvApi.updateText(app.id, text), onSuccess: onDone });
  return (
    <form
      className="enter flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <TextAreaField
        label="CV text"
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={12}
        maxLength={MAX_CV_TEXT}
        autoFocus
        hint={`Fix what the file reading got wrong. ${text.length.toLocaleString("en-GB")} of ${MAX_CV_TEXT.toLocaleString("en-GB")} characters.`}
      />
      {save.isError && <FormMessage>{errorText(save.error)}</FormMessage>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" loading={save.isPending}>Save text</Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

/**
 * The CV of one application: the uploaded file (download, remove, replace) and the text
 * the screening reads, which HR or the hiring manager can correct.
 */
export function CvPanel({ app }: { app: Application }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [changed, setChanged] = useState(false);
  const f = app.cv_file;

  const settle = (a: Application, title: string) => {
    qc.setQueryData(["recruiting", "application", app.id], a);
    void qc.invalidateQueries({ queryKey: ["recruiting"] });
    setChanged(true);
    toast({ tone: "success", title });
  };
  const remove = useMutation({
    mutationFn: () => cvApi.remove(app.id),
    onSuccess: (a) => { setRemoving(false); settle(a, "CV file removed"); },
    onError: (e) => toast({ tone: "error", title: "Could not remove the file", body: errorText(e) }),
  });

  return (
    <Panel title="CV" description="The screening reads the CV text below, never the name or e-mail.">
      <div className="flex flex-col gap-4">
        {f && (
          <div key={`${f.filename}-${f.uploaded_at}`} className="enter flex flex-col gap-3 rounded-md border border-line p-3">
            <div className="flex items-start gap-3">
              <FileText aria-hidden className="mt-0.5 size-4 shrink-0 text-muted" />
              <div className="min-w-0">
                <p className="t-body font-[560] break-words">{f.filename}</p>
                <p className="t-small tabular text-muted">
                  {f.content_type === "application/pdf" ? "PDF" : "Text file"}, {fileSize(f.size_bytes)}
                  {f.pages ? `, ${f.pages} ${f.pages === 1 ? "page" : "pages"}` : ""}. Uploaded {formatDateTime(f.uploaded_at)}.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="ghost"
                onClick={() => cvApi.download(app.id, f.filename).catch((e: unknown) => toast({ tone: "error", title: "Download failed", body: errorText(e) }))}
              >
                <Download aria-hidden className="size-4" /> Download
              </Button>
              {app.can_edit_cv && (
                <Button size="sm" variant="ghost" onClick={() => setRemoving(true)}>
                  <Trash2 aria-hidden className="size-4" /> Remove file
                </Button>
              )}
            </div>
          </div>
        )}

        {app.can_edit_cv && <UploadForm appId={app.id} hasFile={!!f} onDone={(a) => { setEditing(false); settle(a, "CV uploaded and read"); }} />}

        <div className="flex flex-col gap-2 border-t border-line pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="t-body font-[560]">{f ? "Text read from the file" : "CV text"}</h3>
            {app.can_edit_cv && !editing && (
              <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
                <Pencil aria-hidden className="size-4" /> {app.cv_text ? "Correct text" : "Add text"}
              </Button>
            )}
          </div>
          {f?.text_truncated && (
            <StatusPill tone="warning">Only the first {MAX_CV_TEXT.toLocaleString("en-GB")} characters were kept</StatusPill>
          )}
          {changed && app.can_screen && (
            <p role="status" className="enter t-small text-muted">The CV text changed. Screen again to score the new text.</p>
          )}
          {editing ? (
            <TextEditor app={app} onCancel={() => setEditing(false)} onDone={(a) => { setEditing(false); settle(a, "CV text saved"); }} />
          ) : app.cv_text ? (
            <p className="max-h-96 overflow-y-auto whitespace-pre-wrap break-words t-body measure">{app.cv_text}</p>
          ) : (
            <p className="t-body text-muted">{app.can_edit_cv ? "No CV text yet. Upload a file or add the text by hand." : "No CV text."}</p>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={removing}
        onOpenChange={setRemoving}
        title="Remove the CV file?"
        body="The stored file is deleted. The CV text stays, so you can still read and correct it."
        confirmLabel="Remove file"
        destructive
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
      />
    </Panel>
  );
}
