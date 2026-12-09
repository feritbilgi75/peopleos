/** Fictional API payloads shared by the payroll screen tests. Not imported by app code. */
export const NOTICE = "Fictional demo data. Rates are simplified and not legal payroll advice.";

export const run = (id: number, period: string, status: string, extra: Record<string, unknown> = {}) => ({
  id, period, status, version: status === "draft" ? 0 : 1,
  calculated_by_user_id: status === "draft" ? null : 2, calculated_at: status === "draft" ? null : "2026-11-27T09:00:00Z",
  approved_by_user_id: status === "approved" ? 3 : null, approved_at: status === "approved" ? "2026-11-27T10:00:00Z" : null,
  employee_count: 12, total_gross: "684000.00", total_net: "512345.67", total_employer_cost: "800000.00",
  data_notice: NOTICE,
  ...extra,
});

export const runSlip = (id: number, name: string) => ({
  id, employee_id: id + 100, employee_number: `E-${id}`, employee_name: name, department_name: "Engineering",
  gross: "57000.00", net: "44210.55", employer_cost: "66000.00", bank_last4: "1234",
});

export const payslip = (id: number, period = "2026-11", status = "approved") => ({
  id, run_id: 1, period, run_status: status, employee_id: 5, employee_name: "Ayla Demir", employee_number: "E-1005",
  gross: "57000.00", ssi_base: "57000.00", taxable_base: "48000.00", employee_ssi: "7980.00", employee_unemployment: "570.00",
  income_tax: "4200.00", stamp_tax: "432.65", other_deductions: "0.00", net: "44210.55",
  employer_ssi: "8835.00", employer_unemployment: "1140.00", employer_cost: "66975.00", bank_account: "**** 1234",
  lines: [
    { code: "BASE", label: "Base salary", kind: "earning", amount: "56100.00" },
    { code: "OVERTIME", label: "Overtime, 3:00 h at 1.5x", kind: "earning", amount: "900.00" },
    { code: "SSI", label: "Social insurance", kind: "deduction", amount: "7980.00" },
    { code: "ER_SSI", label: "Employer social insurance", kind: "employer", amount: "8835.00" },
  ],
  data_notice: NOTICE,
});
