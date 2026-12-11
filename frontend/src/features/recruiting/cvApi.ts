/**
 * CV files on an application (FR-ATS-002 file upload). Types come from api.gen.ts; the
 * multipart upload and the file download are sent by hand because `request` speaks JSON.
 * The browser sets the multipart Content-Type (with the boundary); we must not.
 */
import { ApiError, request, type Schemas } from "@/services/api";
import type { Application } from "@/services/talent/recruiting";

export type CvFile = Schemas["CvFileView"];

const B = "/api/v1/talent/recruiting/applications";
const CSRF_COOKIE = "peopleos_csrf";
const CSRF_HEADER = "X-PeopleOS-CSRF";
export const MAX_CV_BYTES = 2 * 1024 * 1024;
export const MAX_CV_TEXT = 20_000;
export const CV_ACCEPT = ".txt,.pdf,text/plain,application/pdf";

/** A quick check in the browser. The server reads the first bytes and checks again. */
export function cvProblem(file: File | null): string | null {
  if (!file) return "Choose a CV file.";
  if (!/\.(txt|pdf)$/i.test(file.name)) return "Only .txt and text-based .pdf files are accepted.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_CV_BYTES) return "That file is larger than 2 MB.";
  return null;
}

export const fileSize = (n: number) => (n < 1024 ? `${n} bytes` : `${Math.max(1, Math.round(n / 1024))} KB`);

function csrfToken(): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${CSRF_COOKIE}=`))
    ?.slice(CSRF_COOKIE.length + 1);
}

async function failure(res: Response): Promise<ApiError> {
  const data: unknown = await res.json().catch(() => null);
  const err = (data as { error?: { code?: string; message?: string; request_id?: string | null; details?: unknown } } | null)?.error;
  const details = err?.details as { field?: unknown } | undefined;
  return new ApiError(
    res.status,
    err?.code ?? "http_error",
    err?.message ?? (res.status === 413 ? "The file is larger than 2 MB." : `Request failed (${res.status}).`),
    err?.request_id,
    typeof details?.field === "string" ? details.field : undefined,
  );
}

async function send(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, { credentials: "same-origin", ...init });
  } catch {
    throw new ApiError(0, "network_error", "PeopleOS can't reach the server. Check your connection and try again.");
  }
}

async function upload(appId: number, file: File): Promise<Application> {
  const form = new FormData();
  form.append("file", file, file.name);
  const headers: Record<string, string> = { Accept: "application/json" };
  const csrf = csrfToken();
  if (csrf) headers[CSRF_HEADER] = csrf;
  const res = await send(`${B}/${appId}/cv`, { method: "POST", headers, body: form });
  if (!res.ok) throw await failure(res);
  return (await res.json()) as Application;
}

/** Fetches the file with the session cookie, then saves it through a temporary link. */
async function download(appId: number, filename: string): Promise<void> {
  const res = await send(`${B}/${appId}/cv`, { method: "GET" });
  if (!res.ok) throw await failure(res);
  const href = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = href;
  link.download = filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(href);
}

export const cvApi = {
  upload,
  download,
  remove: (appId: number) => request<Application>("DELETE", `${B}/${appId}/cv`),
  updateText: (appId: number, cv_text: string) => request<Application>("PUT", `${B}/${appId}/cv-text`, { body: { cv_text } }),
};
