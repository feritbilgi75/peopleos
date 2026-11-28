/**
 * Module 1 organisation API client (MODULE1_PLAN.md 3.2).
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

export const ORG_BASE = "/api/v1/hr";

export type OrgDepartment = Schemas["OrgDepartmentOut"];
export type OrgPerson = Schemas["OrgPersonOut"];
export type OrgChart = Schemas["OrgChartOut"];
export type OrgPosition = Schemas["OrgPositionOut"];
export type OrgHeadcount = Schemas["OrgHeadcountOut"];
export type OrgHeadcountLine = Schemas["OrgHeadcountLineOut"];
export type OrgAssignment = Schemas["OrgAssignmentOut"];
export type OrgManager = Schemas["OrgManagerOut"];
export type DepartmentInput = Schemas["OrgDepartmentIn"];
export type DepartmentChange = Schemas["OrgDepartmentPatch"];
export type PositionInput = Schemas["OrgPositionIn"];
export type PositionChange = Schemas["OrgPositionPatch"];
export type PositionStatus = OrgPosition["status"];

export const orgApi = {
  tree: () => request<OrgDepartment[]>("GET", `${ORG_BASE}/org/tree`),
  chart: (employeeId: number) => request<OrgChart>("GET", `${ORG_BASE}/org/chart/${employeeId}`),
  createDepartment: (body: DepartmentInput) =>
    request<OrgDepartment>("POST", `${ORG_BASE}/org/departments`, { body }),
  updateDepartment: (id: number, body: DepartmentChange) =>
    request<OrgDepartment>("PATCH", `${ORG_BASE}/org/departments/${id}`, { body }),
  positions: (query: { department_id?: number; status?: PositionStatus } = {}) =>
    request<OrgPosition[]>("GET", `${ORG_BASE}/org/positions`, { query }),
  createPosition: (body: PositionInput) =>
    request<OrgPosition>("POST", `${ORG_BASE}/org/positions`, { body }),
  updatePosition: (id: number, body: PositionChange) =>
    request<OrgPosition>("PATCH", `${ORG_BASE}/org/positions/${id}`, { body }),
  assignPosition: (employeeId: number, positionId: number | null, allowOverBudget = false) =>
    request<OrgAssignment>("PUT", `${ORG_BASE}/employees/${employeeId}/position`, {
      body: { position_id: positionId, allow_over_budget: allowOverBudget },
    }),
  changeManager: (employeeId: number, managerId: number | null) =>
    request<OrgManager>("PUT", `${ORG_BASE}/employees/${employeeId}/manager`, {
      body: { manager_id: managerId },
    }),
  headcount: (query: { as_of?: string; department_id?: number } = {}) =>
    request<OrgHeadcount>("GET", `${ORG_BASE}/org/headcount`, { query }),
};
