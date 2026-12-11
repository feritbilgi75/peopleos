/**
 * The access badge of an access task (with HR's retry) and the files of a task or document.
 *
 * Motion: new badges and file rows use the shared `.enter` entrance (styles/motion.css,
 * Feel.words("soft, quick"): mass 1, 2.24 Hz, zeta 0.975, no overshoot). Callers key them by
 * status or id, so a changed state settles in again. Nothing here sets a duration of its own.
 */
import { useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Download, Paperclip, RotateCw, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { FILE_ACCEPT, fileProblem, lifecycleFilesApi, type AccessRequest, type FileTarget, type LifecycleFile } from "./filesApi";
import { errorText, useRefresh } from "./shared";

const ACCESS: Record<string, { label: string; tone: Tone }> = {
  requested: { label: "requested", tone: "info" },
  provisioned: { label: "provisioned", tone: "success" },
  revoked: { label: "revoked", tone: "success" },
  failed: { label: "failed", tone: "danger" },
  recorded: { label: "recorded", tone: "neutral" },
};

const ERROR_TEXT: Record<string, string> = {
  timeout: "the access service did not answer in time",
  connection_error: "the access service could not be reached",
  case_cancelled: "the case was cancelled",
};

function errorWords(code: string | null | undefined): string | null {
  if (!code) return null;
  if (ERROR_TEXT[code]) return ERROR_TEXT[code];
  const http = /^http_(\d{3})$/.exec(code);
  return http ? `the access service answered ${http[1]}` : code;
}

/** "Access: provisioned" in words, a short reason when it failed, and Retry for HR. */
export function AccessBadge({ request, title }: { request: AccessRequest; title: string }) {
  const toast = useToast();
  const refresh = useRefresh();
  const retry = useMutation({
    mutationFn: () => lifecycleFilesApi.retryAccess(request.id),
    onSuccess: (t) => {
      refresh();
      const ok = t.access_request?.status !== "failed";
      toast({ tone: ok ? "success" : "error", title: ok ? "Access request sent" : "The access request failed again" });
    },
    onError: (e) => toast({ tone: "error", title: "Could not send the access request", body: errorText(e) }),
  });
  const s = ACCESS[request.status] ?? { label: request.status, tone: "neutral" as Tone };
  const reason = request.status === "failed" ? errorWords(request.last_error) : null;
  const hint =
    request.mode === "recorded"
      ? "Recorded only: no outside system is called. A person makes the change and marks the task done."
      : `Sent to the access service${request.attempts ? `, ${request.attempts} attempt${request.attempts === 1 ? "" : "s"}` : ""}.`;
  return (
    <span key={request.status} className="enter inline-flex flex-wrap items-center gap-2" title={hint}>
      <StatusPill tone={s.tone}>Access: {s.label}</StatusPill>
      {reason && <span className="t-small text-danger">({reason})</span>}
      {request.can_retry && (
        <Button
          size="sm"
          variant="ghost"
          loading={retry.isPending}
          aria-label={`Retry the access request for ${title}`}
          onClick={() => retry.mutate()}
        >
          <RotateCw aria-hidden className="size-3.5" />
          Retry
        </Button>
      )}
    </span>
  );
}

/** Files of one task or document: download, delete (when allowed) and attach. */
export function FileList({
  files,
  target,
  canAttach,
  label,
}: {
  files: LifecycleFile[];
  target: FileTarget;
  canAttach: boolean;
  label: string;
}) {
  const toast = useToast();
  const refresh = useRefresh();
  const input = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const add = useMutation({
    mutationFn: (file: File) => lifecycleFilesApi.upload(target, file),
    onSuccess: (f) => {
      setProblem(null);
      refresh();
      toast({ tone: "success", title: "File attached", body: f.filename });
    },
    onError: (e) => setProblem(errorText(e)),
  });
  const remove = useMutation({
    mutationFn: (f: LifecycleFile) => lifecycleFilesApi.remove(f.id),
    onSuccess: () => {
      refresh();
      toast({ tone: "success", title: "File deleted" });
    },
    onError: (e) => toast({ tone: "error", title: "Could not delete the file", body: errorText(e) }),
  });
  const save = useMutation({
    mutationFn: (f: LifecycleFile) => lifecycleFilesApi.download(f),
    onError: (e) => toast({ tone: "error", title: "Could not download the file", body: errorText(e) }),
  });
  if (files.length === 0 && !canAttach) return null;
  return (
    <div className="mt-2 flex flex-col gap-1.5">
      {files.length > 0 && (
        <ul className="flex flex-col gap-1" aria-label={`Files of ${label}`}>
          {files.map((f) => (
            <li key={f.id} className="enter flex flex-wrap items-center gap-2 t-small">
              <Paperclip aria-hidden className="size-3.5 text-muted" />
              <span className="min-w-0 truncate text-ink">{f.filename}</span>
              <span className="tabular text-muted">{Math.max(1, Math.round(f.size_bytes / 1024))} KB</span>
              <Button size="sm" variant="ghost" aria-label={`Download ${f.filename}`} loading={save.isPending && save.variables?.id === f.id} onClick={() => save.mutate(f)}>
                <Download aria-hidden className="size-3.5" />
              </Button>
              {f.can_delete && (
                <Button size="sm" variant="ghost" aria-label={`Delete ${f.filename}`} loading={remove.isPending && remove.variables?.id === f.id} onClick={() => remove.mutate(f)}>
                  <X aria-hidden className="size-3.5" />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {canAttach && (
        <span className="inline-flex items-center gap-2">
          <input
            ref={input}
            type="file"
            accept={FILE_ACCEPT}
            className="sr-only"
            tabIndex={-1}
            aria-label={`File for ${label}`}
            onChange={(e) => {
              const file = e.target.files?.[0] ?? null;
              e.target.value = "";
              const bad = fileProblem(file);
              setProblem(bad);
              if (!bad && file) add.mutate(file);
            }}
          />
          <Button size="sm" variant="secondary" loading={add.isPending} aria-label={`Attach a file to ${label}`} onClick={() => input.current?.click()}>
            <Paperclip aria-hidden className="size-3.5" />
            Attach file
          </Button>
          <span className="t-small text-muted">PDF, TXT, PNG or JPG, up to 2 MB</span>
        </span>
      )}
      {problem && (
        <p role="alert" className="enter t-small text-danger">
          {problem}
        </p>
      )}
    </div>
  );
}
