/**
 * Module 2 onboarding and offboarding API client. Owner: WP-2b.
 * One function per endpoint, built on `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

export const LIFECYCLE_BASE = "/api/v1/talent/lifecycle";

export type CaseSummary = Schemas["LifecycleCaseSummary"];
export type CasePage = Schemas["LifecycleCasePage"];
export type CaseDetail = Schemas["LifecycleCaseView"];
export type CaseInput = Schemas["LifecycleCaseIn"];
export type LifecycleTask = Schemas["LifecycleTaskView"];
export type MyTask = Schemas["LifecycleMyTaskView"];
export type LifecycleDocument = Schemas["LifecycleDocumentView"];
export type AccessRecord = Schemas["LifecycleAccessView"];
export type PlannedItem = Schemas["LifecyclePlannedItemView"];
export type Template = Schemas["LifecycleTemplateView"];
export type TemplateItem = Schemas["LifecycleTemplateItemView"];
export type TemplateItemInput = Schemas["LifecycleItemIn"];
export type TemplateCreateInput = Schemas["LifecycleTemplateCreateIn"];
export type Options = Schemas["LifecycleOptionsView"];
export type OverdueResult = Schemas["LifecycleOverdueResult"];

export type CaseKind = "onboarding" | "offboarding";
export type CaseStatus = "draft" | "pending_approval" | "active" | "completed" | "cancelled" | "rejected";
export type TaskStatus = "open" | "done" | "blocked" | "skipped";
export type DocumentStatus = "missing" | "received" | "verified" | "waived";

const c = (id: number) => `${LIFECYCLE_BASE}/cases/${id}`;

export const lifecycleApi = {
  options: () => request<Options>("GET", `${LIFECYCLE_BASE}/options`),

  templates: (includeInactive = false) =>
    request<Template[]>("GET", `${LIFECYCLE_BASE}/templates`, { query: { include_inactive: includeInactive ? "true" : undefined } }),
  createTemplate: (body: TemplateCreateInput) => request<Template>("POST", `${LIFECYCLE_BASE}/templates`, { body }),
  updateTemplate: (id: number, body: { name: string; items: TemplateItemInput[] }) =>
    request<Template>("PUT", `${LIFECYCLE_BASE}/templates/${id}`, { body }),

  cases: (query: { kind?: CaseKind; status?: CaseStatus; limit?: number; offset?: number } = {}) =>
    request<CasePage>("GET", `${LIFECYCLE_BASE}/cases`, { query }),
  createCase: (body: CaseInput) => request<CaseDetail>("POST", `${LIFECYCLE_BASE}/cases`, { body }),
  getCase: (id: number) => request<CaseDetail>("GET", c(id)),
  submit: (id: number) => request<CaseDetail>("POST", `${c(id)}/submit`),
  approve: (id: number) => request<CaseDetail>("POST", `${c(id)}/approve`),
  reject: (id: number, reason: string) => request<CaseDetail>("POST", `${c(id)}/reject`, { body: { reason } }),
  cancel: (id: number) => request<CaseDetail>("POST", `${c(id)}/cancel`),
  complete: (id: number) => request<CaseDetail>("POST", `${c(id)}/complete`),

  myTasks: (includeClosed = false) =>
    request<MyTask[]>("GET", `${LIFECYCLE_BASE}/tasks/mine`, { query: { include_closed: includeClosed ? "true" : undefined } }),
  setTaskStatus: (id: number, status: TaskStatus, note = "") =>
    request<LifecycleTask>("POST", `${LIFECYCLE_BASE}/tasks/${id}/status`, { body: { status, note } }),
  assignTask: (id: number, assigneeEmployeeId: number | null) =>
    request<LifecycleTask>("POST", `${LIFECYCLE_BASE}/tasks/${id}/assign`, { body: { assignee_employee_id: assigneeEmployeeId } }),
  setDocumentStatus: (id: number, status: DocumentStatus, note = "") =>
    request<LifecycleDocument>("POST", `${LIFECYCLE_BASE}/documents/${id}/status`, { body: { status, note } }),
  access: (employeeId: number) =>
    request<AccessRecord[]>("GET", `${LIFECYCLE_BASE}/access`, { query: { employee_id: employeeId } }),
  notifyOverdue: () => request<OverdueResult>("POST", `${LIFECYCLE_BASE}/overdue/notify`),
};
