/**
 * Module 1 HRIS API client (WP-1a).
 * One function per endpoint, using `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { ApiError, request, type Schemas } from "@/services/api";

export const HRIS_BASE = "/api/v1/hr";

export type EmployeeFile = Schemas["EmployeeFileOut"];
export type HireInput = Schemas["HireIn"];
export type EmployeePatch = Schemas["EmployeePatch"];
export type TerminateInput = Schemas["TerminateIn"];
export type Contract = Schemas["ContractOut"];
export type ContractInput = Schemas["ContractIn"];
export type JobHistoryRow = Schemas["JobHistoryOut"];
export type Qualification = Schemas["QualificationOut"];
export type QualificationInput = Schemas["QualificationIn"];
export type EmployeeDocument = Schemas["DocumentOut"];

export interface DocumentUpload {
  file: File;
  category: string;
  title: string;
  visibility: string;
}

const CSRF_COOKIE = "peopleos_csrf";
const CSRF_HEADER = "X-PeopleOS-CSRF";

function csrfToken(): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${CSRF_COOKIE}=`))
    ?.slice(CSRF_COOKIE.length + 1);
}

/** Turns a non-2xx response into the same ApiError that `request` throws. */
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

const emp = (id: number) => `${HRIS_BASE}/employees/${id}`;

/** Multipart upload. The browser sets Content-Type (with the boundary); we must not. */
async function uploadDocument(employeeId: number, input: DocumentUpload): Promise<EmployeeDocument> {
  const form = new FormData();
  form.append("file", input.file, input.file.name);
  form.append("category", input.category);
  form.append("title", input.title);
  form.append("visibility", input.visibility);
  const headers: Record<string, string> = { Accept: "application/json" };
  const csrf = csrfToken();
  if (csrf) headers[CSRF_HEADER] = csrf;
  const res = await send(`${emp(employeeId)}/documents`, { method: "POST", headers, body: form });
  if (!res.ok) throw await failure(res);
  return (await res.json()) as EmployeeDocument;
}

async function fetchDocument(employeeId: number, documentId: number): Promise<Blob> {
  const res = await send(`${emp(employeeId)}/documents/${documentId}`, { method: "GET" });
  if (!res.ok) throw await failure(res);
  return res.blob();
}

/** Fetches the file with the session cookie, then saves it through a temporary link. */
async function downloadDocument(employeeId: number, doc: Pick<EmployeeDocument, "id" | "filename">): Promise<void> {
  const blob = await fetchDocument(employeeId, doc.id);
  const href = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = href;
  link.download = doc.filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(href);
}

export const hrisApi = {
  getFile: (id: number) => request<EmployeeFile>("GET", emp(id)),
  hire: (body: HireInput) => request<EmployeeFile>("POST", `${HRIS_BASE}/employees`, { body }),
  updateEmployee: (id: number, body: Partial<EmployeePatch>) => request<EmployeeFile>("PATCH", emp(id), { body }),
  terminate: (id: number, body: TerminateInput) => request<EmployeeFile>("POST", `${emp(id)}/terminate`, { body }),

  contracts: (id: number) => request<Contract[]>("GET", `${emp(id)}/contracts`),
  addContract: (id: number, body: ContractInput) => request<Contract>("POST", `${emp(id)}/contracts`, { body }),

  jobHistory: (id: number) => request<JobHistoryRow[]>("GET", `${emp(id)}/job-history`),

  qualifications: (id: number) => request<Qualification[]>("GET", `${emp(id)}/qualifications`),
  addQualification: (id: number, body: QualificationInput) =>
    request<Qualification>("POST", `${emp(id)}/qualifications`, { body }),
  removeQualification: (id: number, qualificationId: number) =>
    request<void>("DELETE", `${emp(id)}/qualifications/${qualificationId}`),

  documents: (id: number) => request<EmployeeDocument[]>("GET", `${emp(id)}/documents`),
  uploadDocument,
  downloadDocument,
  deleteDocument: (id: number, documentId: number) => request<void>("DELETE", `${emp(id)}/documents/${documentId}`),
};
