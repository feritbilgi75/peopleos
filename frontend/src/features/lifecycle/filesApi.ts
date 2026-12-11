/**
 * Files on joiner and leaver tasks and documents, and the access request retry.
 * Types come from api.gen.ts. The multipart upload is sent by hand because `request` sends
 * JSON; the browser sets Content-Type with its boundary, so we must not.
 */
import { ApiError, request, type Schemas } from "@/services/api";
import { LIFECYCLE_BASE, type LifecycleTask } from "@/services/talent/lifecycle";

export type LifecycleFile = Schemas["LifecycleFileView"];
export type AccessRequest = Schemas["LifecycleAccessRequestView"];

const CSRF_COOKIE = "peopleos_csrf";
const CSRF_HEADER = "X-PeopleOS-CSRF";
export const MAX_FILE_BYTES = 2 * 1024 * 1024;
export const FILE_ACCEPT = ".pdf,.txt,.png,.jpg,.jpeg,application/pdf,text/plain,image/png,image/jpeg";

/** A quick check in the browser. The server checks the first bytes again. */
export function fileProblem(file: File | null): string | null {
  if (!file) return "Choose a file to attach.";
  if (!/\.(pdf|txt|png|jpe?g)$/i.test(file.name)) return "Only PDF, TXT, PNG and JPG files are accepted.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_FILE_BYTES) return "That file is larger than 2 MB.";
  return null;
}

function csrfToken(): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${CSRF_COOKIE}=`))
    ?.slice(CSRF_COOKIE.length + 1);
}

async function failure(res: Response): Promise<ApiError> {
  const data: unknown = await res.json().catch(() => null);
  const err = (data as { error?: { code?: string; message?: string; request_id?: string | null } } | null)?.error;
  return new ApiError(res.status, err?.code ?? "http_error", err?.message ?? `Request failed (${res.status}).`, err?.request_id);
}

async function send(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, { credentials: "same-origin", ...init });
  } catch {
    throw new ApiError(0, "network_error", "PeopleOS can't reach the server. Check your connection and try again.");
  }
}

export type FileTarget = { kind: "task" | "document"; id: number };

async function upload(target: FileTarget, file: File): Promise<LifecycleFile> {
  const form = new FormData();
  form.append("file", file, file.name);
  const headers: Record<string, string> = { Accept: "application/json" };
  const csrf = csrfToken();
  if (csrf) headers[CSRF_HEADER] = csrf;
  const path = target.kind === "task" ? "tasks" : "documents";
  const res = await send(`${LIFECYCLE_BASE}/${path}/${target.id}/files`, { method: "POST", headers, body: form });
  if (!res.ok) throw await failure(res);
  return (await res.json()) as LifecycleFile;
}

/** Fetches the file with the session cookie, then saves it through a temporary link. */
async function download(file: Pick<LifecycleFile, "id" | "filename">): Promise<void> {
  const res = await send(`${LIFECYCLE_BASE}/files/${file.id}`, { method: "GET" });
  if (!res.ok) throw await failure(res);
  const href = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = href;
  link.download = file.filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(href);
}

export const lifecycleFilesApi = {
  upload,
  download,
  remove: (fileId: number) => request<void>("DELETE", `${LIFECYCLE_BASE}/files/${fileId}`),
  retryAccess: (requestId: number) => request<LifecycleTask>("POST", `${LIFECYCLE_BASE}/access-requests/${requestId}/retry`),
};
