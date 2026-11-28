/**
 * Module 1 payroll API client. Owner: WP-1d.
 * One function per endpoint, all through `request` from "@/services/api" (it adds the CSRF
 * header on writes and turns the error body into an ApiError). The one exception is the CSV
 * download, which is not JSON. Types come from api.gen.ts (scripts/export_openapi.sh).
 *
 * Money fields arrive as strings ("57000.00") and stay strings: the UI formats them for
 * display and never does arithmetic on them.
 */
import { ApiError, request, type ApiErrorBody, type Schemas } from "@/services/api";

export const PAYROLL_BASE = "/api/v1/hr";

export type Run = Schemas["RunOut"];
export type RunDetail = Schemas["RunDetailOut"];
export type RunPayslip = Schemas["RunPayslipOut"];
export type Payslip = Schemas["PayslipOut"];
export type PayslipSummary = Schemas["PayslipSummaryOut"];
export type StatutoryReport = Schemas["StatutoryReportOut"];
export type ReportRow = Schemas["ReportRowOut"];
export type BenefitPlan = Schemas["BenefitPlanOut"];
export type BenefitPlanInput = Schemas["BenefitPlanIn"];
export type BenefitPlanPatch = Schemas["BenefitPlanPatch"];
export type Enrollment = Schemas["EnrollmentOut"];
export type BankChange = Schemas["BankChangeOut"];
export type PayHistory = Schemas["PayHistoryOut"];
export type PayChange = Schemas["PayChangeOut"];
export type PayChangeInput = Schemas["PayChangeIn"];
export type Bonus = Schemas["BonusOut"];
export type BonusInput = Schemas["BonusIn"];
export type Deduction = Schemas["DeductionOut"];
export type DeductionInput = Schemas["DeductionIn"];
export type BankChangeStatus = "pending" | "approved" | "rejected";

const p = (path: string) => `${PAYROLL_BASE}${path}`;

export const payrollApi = {
  // Runs
  runs: () => request<Run[]>("GET", p("/payroll/runs")),
  createRun: (period: string) => request<Run>("POST", p("/payroll/runs"), { body: { period } }),
  run: (id: number) => request<RunDetail>("GET", p(`/payroll/runs/${id}`)),
  calculate: (id: number) => request<Run>("POST", p(`/payroll/runs/${id}/calculate`)),
  approve: (id: number, version: number) => request<Run>("POST", p(`/payroll/runs/${id}/approve`), { body: { version } }),
  statutoryReport: (id: number) => request<StatutoryReport>("GET", p(`/payroll/runs/${id}/statutory-report`)),
  /** The same report as a CSV file. Not JSON, so it cannot go through `request`. */
  async statutoryReportCsv(id: number): Promise<Blob> {
    const url = new URL(p(`/payroll/runs/${id}/statutory-report`), window.location.origin);
    url.searchParams.set("format", "csv");
    let res: Response;
    try {
      res = await fetch(url, { headers: { Accept: "text/csv" }, credentials: "same-origin" });
    } catch {
      throw new ApiError(0, "network_error", "PeopleOS can't reach the server. Check your connection and try again.");
    }
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as ApiErrorBody | null;
      throw new ApiError(res.status, body?.error?.code ?? "http_error", body?.error?.message ?? `Request failed (${res.status}).`, body?.error?.request_id);
    }
    return res.blob();
  },

  // Payslips
  myPayslips: () => request<PayslipSummary[]>("GET", p("/payroll/payslips/me")),
  payslip: (id: number) => request<Payslip>("GET", p(`/payroll/payslips/${id}`)),

  // Benefit plans and enrolments
  plans: () => request<BenefitPlan[]>("GET", p("/payroll/benefit-plans")),
  createPlan: (body: BenefitPlanInput) => request<BenefitPlan>("POST", p("/payroll/benefit-plans"), { body }),
  updatePlan: (id: number, body: BenefitPlanPatch) => request<BenefitPlan>("PATCH", p(`/payroll/benefit-plans/${id}`), { body }),
  employeeBenefits: (employeeId: number) => request<Enrollment[]>("GET", p(`/payroll/employees/${employeeId}/benefits`)),
  enroll: (employee_id: number, plan_id: number, start_period: string) =>
    request<Enrollment>("POST", p("/payroll/enrollments"), { body: { employee_id, plan_id, start_period } }),
  endEnrollment: (id: number, end_period: string) =>
    request<Enrollment>("POST", p(`/payroll/enrollments/${id}/end`), { body: { end_period } }),

  // Pay history, pay changes, bonuses and deductions of one employee
  payHistory: (employeeId: number) => request<PayHistory>("GET", p(`/payroll/employees/${employeeId}/pay-history`)),
  changePay: (employeeId: number, body: PayChangeInput) =>
    request<PayChange>("POST", p(`/payroll/employees/${employeeId}/pay-changes`), { body }),
  addBonus: (body: BonusInput) => request<Bonus>("POST", p("/payroll/bonuses"), { body }),
  deleteBonus: (id: number) => request<void>("DELETE", p(`/payroll/bonuses/${id}`)),
  deleteDeduction: (id: number) => request<void>("DELETE", p(`/payroll/deductions/${id}`)),
  addDeduction: (body: DeductionInput) => request<Deduction>("POST", p("/payroll/deductions"), { body }),

  // Bank detail changes
  bankChanges: (status: BankChangeStatus) => request<BankChange[]>("GET", p("/bank-changes"), { query: { status } }),
  decideBankChange: (id: number, decision: "approve" | "reject", note?: string) =>
    request<BankChange>("POST", p(`/bank-changes/${id}/decide`), { body: { decision, note: note || null } }),
};
