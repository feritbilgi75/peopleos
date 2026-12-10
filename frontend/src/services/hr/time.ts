/**
 * Module 1 time and leave API client. Owner: WP-1c.
 * One function per endpoint, built on `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

export const TIME_BASE = "/api/v1/hr";

export type TimesheetWeek = Schemas["TimesheetWeekView"];
export type TimeDay = Schemas["TimeDayView"];
export type TimeEntry = Schemas["TimeEntryView"];
export type TeamWeek = Schemas["TimeTeamWeek"];
export type TeamRow = Schemas["TimeTeamRow"];
export type AbsenceRecord = Schemas["AbsenceRecordView"];
export type AbsencePage = Schemas["AbsenceRecordPage"];
export type LeaveBalanceRow = Schemas["LeaveBalanceView"];
export type LeaveLedger = Schemas["LeaveLedgerView"];
export type LeaveLedgerLine = Schemas["LeaveLedgerLineView"];
export type EntitlementResult = Schemas["LeaveEntitlementResult"];
export type FlexArrangement = Schemas["FlexArrangementView"];
export type FlexInput = Schemas["FlexIn"];
export type AbsenceInput = Schemas["AbsenceIn"];
export type AdjustmentInput = Schemas["AdjustmentIn"];
export type LeaveRequest = Schemas["LeaveRequestView"];
export type LeaveRequestInput = Schemas["LeaveRequestIn"];
export type Decision = "approve" | "reject";

export const timeApi = {
  clockIn: () => request<TimeEntry>("POST", `${TIME_BASE}/time/clock-in`),
  clockOut: () => request<TimeEntry>("POST", `${TIME_BASE}/time/clock-out`),
  addEntry: (body: { work_date: string; start: string; end: string }) =>
    request<TimeEntry>("POST", `${TIME_BASE}/time/entries`, { body }),
  deleteEntry: (id: number) => request<void>("DELETE", `${TIME_BASE}/time/entries/${id}`),
  week: (employeeId: number, week?: string) =>
    request<TimesheetWeek>("GET", `${TIME_BASE}/time/timesheets/${employeeId}`, { query: { week } }),
  submit: (timesheetId: number) =>
    request<TimesheetWeek>("POST", `${TIME_BASE}/time/timesheets/${timesheetId}/submit`),
  decide: (timesheetId: number, decision: Decision, note?: string) =>
    request<TimesheetWeek>("POST", `${TIME_BASE}/time/timesheets/${timesheetId}/decide`, {
      body: { decision, note: note || null },
    }),
  team: (query: { week?: string; department_id?: number }) =>
    request<TeamWeek>("GET", `${TIME_BASE}/time/team`, { query }),

  absences: (query: { employee_id?: number; year?: number; limit: number; offset: number }) =>
    request<AbsencePage>("GET", `${TIME_BASE}/absences`, { query }),
  recordAbsence: (body: AbsenceInput) => request<AbsenceRecord>("POST", `${TIME_BASE}/absences`, { body }),

  ledger: (employeeId: number, year?: number) =>
    request<LeaveLedger>("GET", `${TIME_BASE}/leave/${employeeId}/ledger`, { query: { year } }),
  adjust: (body: AdjustmentInput) => request<LeaveBalanceRow>("POST", `${TIME_BASE}/leave/adjustments`, { body }),
  runEntitlements: (year: number) =>
    request<EntitlementResult>("POST", `${TIME_BASE}/leave/entitlements/run`, { body: { year } }),

  // Leave requests (FR-TIME-009): Module 1 endpoints; Module 4's workflow engine runs them.
  leaveRequests: () => request<LeaveRequest[]>("GET", `${TIME_BASE}/leave/requests`),
  requestLeave: (body: LeaveRequestInput, idempotencyKey: string) =>
    request<LeaveRequest>("POST", `${TIME_BASE}/leave/requests`, {
      body,
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  cancelLeave: (id: number, reason?: string) =>
    request<LeaveRequest>("POST", `${TIME_BASE}/leave/requests/${id}/cancel`, { body: { reason: reason || null } }),
  leaveApprovals: () => request<LeaveRequest[]>("GET", `${TIME_BASE}/leave/approvals`),
  decideLeave: (id: number, decision: Decision, note?: string) =>
    request<LeaveRequest>("POST", `${TIME_BASE}/leave/requests/${id}/decide`, {
      body: { decision, note: note || null },
    }),

  flex: (query: { employee_id?: number; scope?: "mine" | "team"; status?: "requested" | "approved" | "rejected" }) =>
    request<FlexArrangement[]>("GET", `${TIME_BASE}/flex`, { query }),
  requestFlex: (body: FlexInput) => request<FlexArrangement>("POST", `${TIME_BASE}/flex`, { body }),
  endFlex: (id: number) => request<FlexArrangement>("POST", `${TIME_BASE}/flex/${id}/end`),
  decideFlex: (id: number, decision: Decision, note?: string) =>
    request<FlexArrangement>("POST", `${TIME_BASE}/flex/${id}/decide`, { body: { decision, note: note || null } }),
};
