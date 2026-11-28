/**
 * Module 2 careers API client. Owner: WP-2e.
 * One function per endpoint, built on `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

export const CAREER_BASE = "/api/v1/talent/career";

export type CareerPath = Schemas["CareerPathView"];
export type CareerStep = Schemas["CareerStepView"];
export type CareerPathInput = Schemas["CareerPathIn"];
export type CareerPathCreateInput = Schemas["CareerPathCreateIn"];
export type CareerStepInput = Schemas["CareerStepIn"];
export type CareerTargetResult = Schemas["CareerTargetResult"];
export type CareerReadiness = Schemas["CareerReadinessView"];
export type CareerStepReadiness = Schemas["CareerStepReadinessView"];
export type CareerGap = Schemas["CareerGapView"];
export type CareerOpening = Schemas["CareerOpeningView"];
export type CareerApplication = Schemas["CareerApplicationView"];
export type CareerSuggestions = Schemas["CareerSuggestionsView"];
export type CareerSuggestion = Schemas["CareerSuggestionView"];
export type CareerCriterion = Schemas["CareerCriterionView"];
export type CareerNomination = Schemas["CareerNominationView"];
export type CareerPosition = Schemas["CareerPositionView"];
export type CareerCritical = Schemas["CareerCriticalView"];
export type CareerCriticalOverview = Schemas["CareerCriticalOverview"];
export type CareerPlan = Schemas["CareerPlanView"];
export type CareerPlanInput = Schemas["CareerPlanIn"];
export type CareerPlanCreateInput = Schemas["CareerPlanCreateIn"];
export type CareerSuccessor = Schemas["CareerSuccessorView"];
export type CareerSuccessorInput = Schemas["CareerSuccessorIn"];
export type CareerWarning = Schemas["CareerWarningView"];
export type CareerSyncResult = Schemas["CareerSyncResult"];

export type NominationStatus = "nominated" | "confirmed" | "declined" | "withdrawn";
export type Readiness = "ready_now" | "one_to_two_years" | "later";

const idKey = () => `career-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

export const careerApi = {
  paths: () => request<CareerPath[]>("GET", `${CAREER_BASE}/paths`),
  createPath: (body: CareerPathCreateInput) => request<CareerPath>("POST", `${CAREER_BASE}/paths`, { body }),
  updatePath: (key: string, body: CareerPathInput) =>
    request<CareerPath>("PUT", `${CAREER_BASE}/paths/${key}`, { body }),

  target: () => request<CareerTargetResult>("GET", `${CAREER_BASE}/me/target`),
  setTarget: (step_id: number) => request<CareerTargetResult>("PUT", `${CAREER_BASE}/me/target`, { body: { step_id } }),
  clearTarget: () => request<CareerTargetResult>("DELETE", `${CAREER_BASE}/me/target`),
  readiness: () => request<CareerReadiness>("GET", `${CAREER_BASE}/me/readiness`),

  openings: () => request<CareerOpening[]>("GET", `${CAREER_BASE}/openings`),
  applications: () => request<CareerApplication[]>("GET", `${CAREER_BASE}/me/applications`),
  apply: (requisitionId: number, note: string) =>
    request<CareerApplication>("POST", `${CAREER_BASE}/openings/${requisitionId}/apply`, {
      body: { note },
      headers: { "Idempotency-Key": idKey() },
    }),

  suggestions: (query: { only_suggested?: boolean; department_id?: number } = {}) =>
    request<CareerSuggestions>("GET", `${CAREER_BASE}/potential/suggestions`, {
      query: { only_suggested: query.only_suggested === false ? "false" : undefined, department_id: query.department_id },
    }),
  nominations: (status?: NominationStatus) =>
    request<CareerNomination[]>("GET", `${CAREER_BASE}/potential/nominations`, { query: { status } }),
  nominate: (employee_id: number, reason: string) =>
    request<CareerNomination>("POST", `${CAREER_BASE}/potential/nominations`, { body: { employee_id, reason } }),
  decide: (id: number, decision: "confirmed" | "declined", note: string) =>
    request<CareerNomination>("POST", `${CAREER_BASE}/potential/nominations/${id}/decide`, { body: { decision, note } }),
  withdraw: (id: number) => request<CareerNomination>("POST", `${CAREER_BASE}/potential/nominations/${id}/withdraw`),

  positions: () => request<CareerPosition[]>("GET", `${CAREER_BASE}/succession/positions`),
  critical: () => request<CareerCriticalOverview>("GET", `${CAREER_BASE}/succession/critical`),
  markCritical: (positionId: number, reason: string) =>
    request<CareerCritical>("PUT", `${CAREER_BASE}/succession/critical/${positionId}`, { body: { reason } }),
  unmarkCritical: (positionId: number) => request<void>("DELETE", `${CAREER_BASE}/succession/critical/${positionId}`),
  plans: () => request<CareerPlan[]>("GET", `${CAREER_BASE}/succession/plans`),
  plan: (id: number) => request<CareerPlan>("GET", `${CAREER_BASE}/succession/plans/${id}`),
  createPlan: (body: CareerPlanCreateInput) => request<CareerPlan>("POST", `${CAREER_BASE}/succession/plans`, { body }),
  updatePlan: (id: number, body: CareerPlanInput) =>
    request<CareerPlan>("PUT", `${CAREER_BASE}/succession/plans/${id}`, { body }),
  setSuccessors: (id: number, successors: CareerSuccessorInput[]) =>
    request<CareerPlan>("PUT", `${CAREER_BASE}/succession/plans/${id}/successors`, { body: { successors } }),
};
