/**
 * Module 2 recruiting API client. Owner: WP-2a.
 * One function per endpoint, built on `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

export const RECRUITING_BASE = "/api/v1/talent/recruiting";

export type RequisitionSummary = Schemas["RequisitionSummaryView"];
export type Requisition = Schemas["RequisitionView"];
export type RequisitionInput = Schemas["RequisitionIn"];
export type Pipeline = Schemas["PipelineView"];
export type PipelineColumn = Schemas["PipelineColumnView"];
export type ApplicationSummary = Schemas["ApplicationSummaryView"];
export type Application = Schemas["ApplicationView"];
export type Candidate = Schemas["CandidateView"];
export type CandidateRow = Schemas["CandidateRow"];
export type CandidatePage = Schemas["CandidatePage"];
export type CandidateDetail = Schemas["CandidateDetailView"];
export type Screening = Schemas["ScreeningView"];
export type ScreeningTerm = Schemas["TermView"];
export type Interview = Schemas["InterviewView"];
export type MyInterview = Schemas["InterviewMineView"];
export type Feedback = Schemas["FeedbackView"];
export type SkillOption = Schemas["SkillOption"];
export type PositionOption = Schemas["PositionOption"];

export type Stage = "applied" | "screening" | "interview" | "offer" | "hired" | "rejected" | "withdrawn";
export type RequisitionStatus = "draft" | "pending" | "open" | "on_hold" | "closed" | "cancelled";
export type InterviewKind = "screening_call" | "technical" | "panel" | "culture";
export type Recommendation = "strong_yes" | "yes" | "no" | "strong_no";
export type CandidateSource = "referral" | "job_board" | "agency" | "internal" | "other";

const B = RECRUITING_BASE;

export const recruitingApi = {
  skills: () => request<SkillOption[]>("GET", `${B}/skills`),
  positions: (departmentId?: number) =>
    request<PositionOption[]>("GET", `${B}/positions`, { query: { department_id: departmentId } }),

  requisitions: (status?: string) =>
    request<RequisitionSummary[]>("GET", `${B}/requisitions`, { query: { status } }),
  requisition: (id: number) => request<Requisition>("GET", `${B}/requisitions/${id}`),
  createRequisition: (body: RequisitionInput, idempotencyKey: string) =>
    request<Requisition>("POST", `${B}/requisitions`, { body, headers: { "Idempotency-Key": idempotencyKey } }),
  updateRequisition: (id: number, body: RequisitionInput) =>
    request<Requisition>("PATCH", `${B}/requisitions/${id}`, { body }),
  submitRequisition: (id: number) => request<Requisition>("POST", `${B}/requisitions/${id}/submit`),
  approveRequisition: (id: number) => request<Requisition>("POST", `${B}/requisitions/${id}/approve`),
  rejectRequisition: (id: number, reason: string) =>
    request<Requisition>("POST", `${B}/requisitions/${id}/reject`, { body: { reason } }),
  setRequisitionStatus: (id: number, status: "open" | "on_hold" | "closed" | "cancelled") =>
    request<Requisition>("POST", `${B}/requisitions/${id}/status`, { body: { status } }),
  pipeline: (id: number) => request<Pipeline>("GET", `${B}/requisitions/${id}/pipeline`),

  candidates: (query: { q?: string; limit: number; offset: number }) =>
    request<CandidatePage>("GET", `${B}/candidates`, { query }),
  candidate: (id: number) => request<CandidateDetail>("GET", `${B}/candidates/${id}`),
  createCandidate: (body: { display_name: string; email: string; source: CandidateSource }) =>
    request<Candidate>("POST", `${B}/candidates`, { body }),

  createApplication: (
    body: { candidate_id: number; requisition_id: number; cv_text: string },
    idempotencyKey: string,
  ) => request<Application>("POST", `${B}/applications`, { body, headers: { "Idempotency-Key": idempotencyKey } }),
  application: (id: number) => request<Application>("GET", `${B}/applications/${id}`),
  screen: (id: number) => request<Screening>("POST", `${B}/applications/${id}/screen`),
  moveStage: (id: number, stage: Stage, reason?: string) =>
    request<Application>("POST", `${B}/applications/${id}/stage`, { body: { stage, reason: reason || null } }),
  scheduleInterview: (
    id: number,
    body: { kind: InterviewKind; scheduled_at: string; duration_min: number; panelist_employee_ids: number[] },
  ) => request<Interview>("POST", `${B}/applications/${id}/interviews`, { body }),
  cancelInterview: (id: number) => request<Interview>("POST", `${B}/interviews/${id}/cancel`),
  feedbackFor: (applicationId: number) => request<Feedback[]>("GET", `${B}/applications/${applicationId}/feedback`),
  decide: (id: number, body: { outcome: "hire" | "reject"; reason: string; start_date?: string }) =>
    request<Application>("POST", `${B}/applications/${id}/decision`, { body }),

  myInterviews: () => request<MyInterview[]>("GET", `${B}/interviews/mine`),
  submitFeedback: (
    interviewId: number,
    body: { ratings: Record<string, number>; recommendation: Recommendation; notes: string },
  ) => request<Feedback>("POST", `${B}/interviews/${interviewId}/feedback`, { body }),
};
