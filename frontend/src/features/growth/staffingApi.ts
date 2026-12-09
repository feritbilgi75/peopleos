/**
 * Recruitment and workforce allocation decision support (FR-DECISION-007/008).
 * One function per endpoint, built on `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

const BASE = "/api/v1/decision";

export type OpenRequisition = Schemas["RequisitionOut"];
export type Shortlist = Schemas["ShortlistOut"];
export type RankedApplication = Schemas["RankedApplicationOut"];
export type AllocationOption = Schemas["AllocationOut"];
export type StaffingRecommendation = Schemas["StaffingRecommendationOut"];
export type StaffingKind = StaffingRecommendation["kind"];

export const staffingApi = {
  requisitions: () => request<OpenRequisition[]>("GET", `${BASE}/requisitions`),
  shortlist: (id: number) => request<Shortlist>("GET", `${BASE}/requisitions/${id}/shortlist`),
  allocation: () => request<AllocationOption[]>("GET", `${BASE}/allocation`),
  recommendations: (kind: StaffingKind, status?: string) =>
    request<StaffingRecommendation[]>("GET", `${BASE}/staffing-recommendations`, { query: { kind, status } }),
  proposeRecruitment: (requisition_id: number) =>
    request<StaffingRecommendation>("POST", `${BASE}/staffing-recommendations`, { body: { kind: "recruitment", requisition_id } }),
  proposeAllocation: (department_id: number, skill_key: string) =>
    request<StaffingRecommendation>("POST", `${BASE}/staffing-recommendations`, { body: { kind: "allocation", department_id, skill_key } }),
  review: (id: number, decision: "accept" | "dismiss", note?: string) =>
    request<StaffingRecommendation>("POST", `${BASE}/staffing-recommendations/${id}/review`, { body: { decision, note: note || null } }),
};
