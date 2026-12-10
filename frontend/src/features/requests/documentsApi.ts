/**
 * Request documents (FR-WORKFLOW-012) and department queues (FR-WORKFLOW-013).
 * Types come from api.gen.ts; the multipart upload is sent by hand because `request`
 * sends JSON. The browser sets Content-Type (with the boundary); we must not.
 */
import { ApiError, request, type Schemas } from "@/services/api";

export type RequestDocument = Schemas["RequestDocumentOut"];
export type RequestDocumentReview = Schemas["RequestDocumentReviewIn"];
export type Team = Schemas["TeamOut"];

const BASE = "/api/v1/workflows";
const CSRF_COOKIE = "peopleos_csrf";
const CSRF_HEADER = "X-PeopleOS-CSRF";
export const MAX_DOCUMENT_BYTES = 2 * 1024 * 1024;
export const DOCUMENT_ACCEPT = ".txt,.csv,.pdf,text/plain,text/csv,application/pdf";

/** A quick check in the browser. The server checks the real content again. */
export function documentProblem(file: File | null): string | null {
  if (!file) return "Choose a file to attach.";
  if (!/\.(txt|csv|pdf)$/i.test(file.name)) return "Only .txt, .csv and text-based .pdf files are accepted.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_DOCUMENT_BYTES) return "That file is larger than 2 MB.";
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
  const err = (data as { error?: { code?: string; message?: string; request_id?: string | null; details?: unknown } } | null)?.error;
  const details = err?.details as { field?: unknown } | undefined;
  return new ApiError(
    res.status,
    err?.code ?? "http_error",
    err?.message ?? `Request failed (${res.status}).`,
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

async function upload(instanceId: number, file: File): Promise<RequestDocument> {
  const form = new FormData();
  form.append("file", file, file.name);
  const headers: Record<string, string> = { Accept: "application/json" };
  const csrf = csrfToken();
  if (csrf) headers[CSRF_HEADER] = csrf;
  const res = await send(`${BASE}/requests/${instanceId}/documents`, { method: "POST", headers, body: form });
  if (!res.ok) throw await failure(res);
  return (await res.json()) as RequestDocument;
}

/** Fetches the file with the session cookie, then saves it through a temporary link. */
async function download(doc: Pick<RequestDocument, "id" | "filename">): Promise<void> {
  const res = await send(`${BASE}/documents/${doc.id}/content`, { method: "GET" });
  if (!res.ok) throw await failure(res);
  const href = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = href;
  link.download = doc.filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(href);
}

export const documentsApi = {
  list: (instanceId: number) => request<RequestDocument[]>("GET", `${BASE}/requests/${instanceId}/documents`),
  upload,
  download,
  review: (documentId: number, body: RequestDocumentReview) =>
    request<RequestDocument>("POST", `${BASE}/documents/${documentId}/review`, { body }),
  teams: () => request<Team[]>("GET", `${BASE}/teams`),
};

export const DOCUMENT_KINDS: { value: RequestDocumentReview["kind"]; label: string }[] = [
  { value: "medical_report", label: "Medical report" },
  { value: "expense_receipt", label: "Receipt or invoice" },
  { value: "contract", label: "Contract or signed form" },
  { value: "other", label: "Identity or other document" },
];
