/**
 * Typed HTTP client for the PeopleOS API.
 *
 * Types come from src/types/api.gen.ts, generated from the backend's OpenAPI document
 * (scripts/export_openapi.sh), so the UI cannot drift from the real contract.
 * Mutating requests send the CSRF double-submit header (QA-SEC-006).
 */
import type { components } from "@/types/api.gen";

export type Schemas = components["schemas"];
export type Me = Schemas["MeResponse"];
export type EmployeePage = Schemas["EmployeePage"];
export type EmployeeSummary = Schemas["EmployeeSummary"];
export type EmployeeProfile = Schemas["EmployeeProfile"];
export type Compensation = Schemas["CompensationOut"];
export type LeaveBalance = Schemas["LeaveBalanceOut"];
export type Department = Schemas["DepartmentOut"];
export type AuditPage = Schemas["AuditPage"];
export type ChainVerification = Schemas["ChainVerificationOut"];
// Module 4
export type Definition = Schemas["DefinitionOut"];
export type DefinitionInput = Schemas["DefinitionIn"];
export type FormFieldSpec = Schemas["FieldOut"];
export type Instance = Schemas["InstanceOut"];
export type InstanceDetail = Schemas["InstanceDetailOut"];
export type InstancePage = Schemas["InstancePage"];
export type InboxItem = Schemas["InboxItemOut"];
export type NotificationInbox = Schemas["NotificationInbox"];
export type CopilotMessage = Schemas["MessageOut"];
export type Conversation = Schemas["ConversationOut"];
export type AskResult = Schemas["AskOut"];
export type Policy = Schemas["PolicyOut"];
export type PolicyInput = Schemas["PolicyIn"];
export type Skill = Schemas["SkillOut"];
export type MySkill = Schemas["MySkillOut"];
export type RoleProfile = Schemas["RoleOut"];
export type RoleInput = Schemas["RoleIn"];
export type Analysis = Schemas["AnalysisOut"];
export type Recommendation = Schemas["RecommendationOut"];
export type Survey = Schemas["SurveyOut"];
export type SurveyInput = Schemas["SurveyIn"];
export type SurveyResults = Schemas["ResultsOut"];
export type ResultGroup = Schemas["GroupOut"];
export type Feedback = Schemas["FeedbackOut"];
export type Recognition = Schemas["RecognitionOut"];
export type RecognitionInput = Schemas["RecognitionIn"];
export type ExperienceSummary = Schemas["ExperienceSummary"];

export interface ApiErrorBody {
  error: { code: string; message: string; request_id?: string | null; details?: unknown };
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string | null;
  readonly field?: string;
  constructor(status: number, code: string, message: string, requestId?: string | null, field?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.field = field;
  }
}

const CSRF_COOKIE = "peopleos_csrf";
const CSRF_HEADER = "X-PeopleOS-CSRF";

function readCookie(name: string): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${name}=`))
    ?.slice(name.length + 1);
}

type Query = Record<string, string | number | undefined | null>;

export async function request<T>(
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  options: { body?: unknown; query?: Query; signal?: AbortSignal; headers?: Record<string, string> } = {},
): Promise<T> {
  const url = new URL(path, window.location.origin);
  for (const [k, v] of Object.entries(options.query ?? {})) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
  }
  const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) headers[CSRF_HEADER] = csrf;
  }
  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers,
      credentials: "same-origin",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "network_error", "PeopleOS can't reach the server. Check your connection and try again.");
  }
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (data as ApiErrorBody | null)?.error;
    const details = err?.details as { field?: unknown } | undefined;
    throw new ApiError(
      res.status,
      err?.code ?? "http_error",
      err?.message ?? `Request failed (${res.status}).`,
      err?.request_id,
      typeof details?.field === "string" ? details.field : undefined,
    );
  }
  return data as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<Me>("POST", "/api/v1/auth/login", { body: { email, password } }),
  logout: () => request<void>("POST", "/api/v1/auth/logout"),
  me: (signal?: AbortSignal) => request<Me>("GET", "/api/v1/me", { signal }),
  modules: () => request<ModuleCatalogue>("GET", "/api/v1/modules"),
  employees: (query: { q?: string; department_id?: number; limit: number; offset: number }) =>
    request<EmployeePage>("GET", "/api/v1/directory/employees", { query }),
  employee: (id: number) => request<EmployeeProfile>("GET", `/api/v1/directory/employees/${id}`),
  compensation: (id: number) =>
    request<Compensation>("GET", `/api/v1/directory/employees/${id}/compensation`),
  leave: (id: number) =>
    request<LeaveBalance[]>("GET", `/api/v1/directory/employees/${id}/leave-balances`),
  departments: () => request<Department[]>("GET", "/api/v1/directory/departments"),
  auditEvents: (query: { limit: number; offset: number; event_type?: string }) =>
    request<AuditPage>("GET", "/api/v1/audit/events", { query }),
  auditVerify: () => request<ChainVerification>("GET", "/api/v1/audit/verify"),
  metrics: () => request<Metrics>("GET", "/api/v1/system/metrics"),
  ready: () => request<{ status: string; checks: Record<string, string> }>("GET", "/health/ready"),

  // Notifications (outbox-delivered)
  notifications: () => request<NotificationInbox>("GET", "/api/v1/notifications"),
  markRead: (ids?: number[]) => request<{ updated: number }>("POST", "/api/v1/notifications/read", { body: { ids: ids ?? null } }),
  summary: () => request<ExperienceSummary>("GET", "/api/v1/experience/summary"),

  // Workflows (§4.2.2)
  definitions: () => request<Definition[]>("GET", "/api/v1/workflows/definitions"),
  saveDefinition: (body: DefinitionInput) => request<Definition>("POST", "/api/v1/workflows/definitions", { body }),
  retireDefinition: (key: string) => request<void>("DELETE", `/api/v1/workflows/definitions/${encodeURIComponent(key)}`),
  submitRequest: (definition_key: string, payload: Record<string, unknown>, idempotencyKey: string) =>
    request<Instance>("POST", "/api/v1/workflows/requests", {
      body: { definition_key, payload },
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  myRequests: () => request<Instance[]>("GET", "/api/v1/workflows/requests/mine"),
  allRequests: (query: { state?: string; limit: number; offset: number }) =>
    request<InstancePage>("GET", "/api/v1/workflows/requests", { query }),
  requestDetail: (id: number) => request<InstanceDetail>("GET", `/api/v1/workflows/requests/${id}`),
  cancelRequest: (id: number, reason?: string) =>
    request<Instance>("POST", `/api/v1/workflows/requests/${id}/cancel`, { body: { reason: reason || null } }),
  inbox: () => request<InboxItem[]>("GET", "/api/v1/workflows/inbox"),
  decide: (taskId: number, action: "approve" | "reject" | "complete", comment?: string) =>
    request<Instance>("POST", `/api/v1/workflows/tasks/${taskId}/decision`, { body: { action, comment: comment || null } }),

  // HR Copilot & policies (§4.2.1)
  ask: (question: string, conversation_id?: number) =>
    request<AskResult>("POST", "/api/v1/copilot/ask", { body: { question, conversation_id: conversation_id ?? null } }),
  conversations: () => request<Conversation[]>("GET", "/api/v1/copilot/conversations"),
  conversation: (id: number) => request<CopilotMessage[]>("GET", `/api/v1/copilot/conversations/${id}`),
  policies: () => request<Policy[]>("GET", "/api/v1/policies"),
  policy: (key: string, version?: number) =>
    request<Policy>("GET", `/api/v1/policies/${encodeURIComponent(key)}`, { query: { version } }),
  policyVersions: (key: string) => request<Policy[]>("GET", `/api/v1/policies/${encodeURIComponent(key)}/versions`),
  publishPolicy: (body: PolicyInput) => request<Policy>("POST", "/api/v1/policies", { body }),

  // Decision support (§4.2.3)
  skills: () => request<Skill[]>("GET", "/api/v1/decision/skills"),
  roleProfiles: () => request<RoleProfile[]>("GET", "/api/v1/decision/roles"),
  saveRoleProfile: (body: RoleInput) => request<RoleProfile>("PUT", "/api/v1/decision/roles", { body }),
  mySkills: () => request<MySkill[]>("GET", "/api/v1/decision/me/skills"),
  myAnalysis: (role_key: string) => request<Analysis>("GET", "/api/v1/decision/me/analysis", { query: { role_key } }),
  employeeAnalysis: (employee_id: number, role_key: string) =>
    request<Analysis>("GET", `/api/v1/decision/employees/${employee_id}/analysis`, { query: { role_key } }),
  matches: (role_key: string, query: { department_id?: number; limit?: number }) =>
    request<Analysis[]>("GET", `/api/v1/decision/roles/${encodeURIComponent(role_key)}/matches`, { query }),
  recommendations: (status?: string) => request<Recommendation[]>("GET", "/api/v1/decision/recommendations", { query: { status } }),
  propose: (employee_id: number, role_key: string, kind: "role_match" | "development") =>
    request<Recommendation>("POST", "/api/v1/decision/recommendations", { body: { employee_id, role_key, kind } }),
  review: (id: number, decision: "accept" | "dismiss", note?: string) =>
    request<Recommendation>("POST", `/api/v1/decision/recommendations/${id}/review`, { body: { decision, note: note || null } }),

  // Engagement (§4.2.4)
  surveys: () => request<Survey[]>("GET", "/api/v1/engagement/surveys"),
  survey: (id: number) => request<Survey>("GET", `/api/v1/engagement/surveys/${id}`),
  createSurvey: (body: SurveyInput) => request<Survey>("POST", "/api/v1/engagement/surveys", { body }),
  setSurveyStatus: (id: number, status: "open" | "closed") =>
    request<Survey>("POST", `/api/v1/engagement/surveys/${id}/status`, { body: { status } }),
  respond: (id: number, answers: Record<string, number | string>) =>
    request<void>("POST", `/api/v1/engagement/surveys/${id}/responses`, { body: { answers } }),
  surveyResults: (id: number) => request<SurveyResults>("GET", `/api/v1/engagement/surveys/${id}/results`),
  feedback: (survey_id?: number) => request<Feedback[]>("GET", "/api/v1/engagement/feedback", { query: { survey_id } }),
  recognitionFeed: () => request<Recognition[]>("GET", "/api/v1/engagement/recognition"),
  recognise: (body: RecognitionInput) => request<Recognition>("POST", "/api/v1/engagement/recognition", { body }),
};

/** /modules and /system/metrics return free-form dicts in OpenAPI; typed here by hand
 *  and checked against backend tests (test_modules_api.py, test_observability.py). */
export type ScopeStatus =
  | "implemented"
  | "partial"
  | "architecture_only"
  | "synthetic_fixture";
export interface Feature { key: string; name: string; pdf_ref: string; summary: string; status: ScopeStatus; note?: string }
export interface HrmModule { key: string; number: number; name: string; purpose: string; status: ScopeStatus; features: Feature[] }
export interface ModuleCatalogue { scope_notice: string; modules: HrmModule[]; platform: Feature[] }
export interface Metrics {
  buckets_ms: (number | string)[];
  routes: Record<string, { requests: number; server_errors: number; latency_histogram: number[] }>;
}
