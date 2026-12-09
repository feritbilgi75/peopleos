/**
 * Module 1 self-service API client (WP-1e).
 * One function per endpoint, built on `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 *
 * No endpoint here takes an employee id: the server reads it from the session.
 */
import { ApiError, request, type Schemas } from "@/services/api";

export const ESS_BASE = "/api/v1/hr";

export type EssMe = Schemas["EssMeOut"];
export type EssProfile = Schemas["EssProfileOut"];
export type EssAlert = Schemas["EssAlertOut"];
export type EssOpenItem = Schemas["EssOpenItemOut"];
export type EssShortcut = Schemas["EssShortcutOut"];
export type EssBalance = Schemas["EssBalanceOut"];
export type EssWeek = Schemas["EssWeekOut"];
export type EssPersonalPatch = Schemas["EssPersonalPatch"];
export type EssBankAccount = Schemas["EssBankAccountOut"];
export type EssBankChange = Schemas["EssBankChangeOut"];
export type EssBankChangeInput = Schemas["EssBankChangeIn"];
export type EssProfileChange = Schemas["EssProfileChangeOut"];
export type EssProfileChanges = Schemas["EssProfileChangesOut"];
export type EssProfileChangeInput = Schemas["EssProfileChangeIn"];
export type EssProfileChangeQueueItem = Schemas["EssProfileChangeQueueOut"];
export type EssProfileChangeStatus = EssProfileChange["status"];
export type EssDocument = Schemas["EssDocumentOut"];
export type EssTeam = Schemas["EssTeamOut"];
export type EssTeamMember = Schemas["EssTeamMemberOut"];
export type EssTeamEvent = Schemas["EssTeamEventOut"];
export type EssPendingTimesheet = Schemas["EssPendingTimesheetOut"];
export type EssPendingFlex = Schemas["EssPendingFlexOut"];

export interface EssUpload {
  file: File;
  category: "certificate" | "other";
  title: string;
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

/** Multipart upload. The browser sets Content-Type (with the boundary); we must not. */
async function uploadDocument(input: EssUpload): Promise<EssDocument> {
  const form = new FormData();
  form.append("file", input.file, input.file.name);
  form.append("category", input.category);
  form.append("title", input.title);
  const headers: Record<string, string> = { Accept: "application/json" };
  const csrf = csrfToken();
  if (csrf) headers[CSRF_HEADER] = csrf;
  const res = await send(`${ESS_BASE}/me/documents`, { method: "POST", headers, body: form });
  if (!res.ok) throw await failure(res);
  return (await res.json()) as EssDocument;
}

/** Fetches the file with the session cookie, then saves it through a temporary link. */
async function downloadDocument(doc: Pick<EssDocument, "id" | "filename">): Promise<void> {
  const res = await send(`${ESS_BASE}/me/documents/${doc.id}`, { method: "GET" });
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

export const essApi = {
  me: () => request<EssMe>("GET", `${ESS_BASE}/me`),
  updatePersonal: (body: Partial<EssPersonalPatch>) => request<EssProfile>("PATCH", `${ESS_BASE}/me/personal`, { body }),

  bankAccount: () => request<EssBankAccount>("GET", `${ESS_BASE}/me/bank-account`),
  requestBankChange: (body: EssBankChangeInput) =>
    request<EssBankChange>("POST", `${ESS_BASE}/me/bank-account/changes`, { body }),

  profileChanges: () => request<EssProfileChanges>("GET", `${ESS_BASE}/me/profile-changes`),
  requestProfileChange: (body: Partial<EssProfileChangeInput>) =>
    request<EssProfileChange>("POST", `${ESS_BASE}/me/profile-changes`, { body }),
  /** HR queue (needs employee:write). */
  profileChangeQueue: (status: EssProfileChangeStatus) =>
    request<EssProfileChangeQueueItem[]>("GET", `${ESS_BASE}/profile-changes?status=${status}`),
  decideProfileChange: (id: number, decision: "approve" | "reject", note: string) =>
    request<EssProfileChangeQueueItem>("POST", `${ESS_BASE}/profile-changes/${id}/decide`, {
      body: { decision, ...(note ? { note } : {}) },
    }),

  documents: () => request<EssDocument[]>("GET", `${ESS_BASE}/me/documents`),
  uploadDocument,
  downloadDocument,
  deleteDocument: (id: number) => request<void>("DELETE", `${ESS_BASE}/me/documents/${id}`),

  team: () => request<EssTeam>("GET", `${ESS_BASE}/team`),
};
