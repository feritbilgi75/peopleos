/**
 * Response bodies for the analytics tests, shaped like the real API (types come from api.gen.ts, so a
 * schema change breaks the build here). The numbers are test inputs for the screens, not data.
 */
import type {
  BreakdownView, EmployeeMatches, ForecastView, Indicator, IndicatorsView, ModelRun, RiskScoreDetail, RiskScorePage,
  RiskSummary, RoleCoverage, SavedForecast, Scenario, ScenarioListItem, ScenarioResult, SkillGaps, SkillSupply,
} from "@/services/analytics/analytics";

export const months = (count: number, endYear = 2026, endMonth = 10): string[] => {
  const out: string[] = [];
  let y = endYear;
  let m = endMonth;
  for (let i = 0; i < count; i++) {
    out.unshift(`${y}-${String(m).padStart(2, "0")}`);
    m -= 1;
    if (m === 0) { m = 12; y -= 1; }
  }
  return out;
};

export function indicator(over: Partial<Indicator> & { key: string }): Indicator {
  const trend = months(12).map((month, i) => ({ month, value: 100 + i, suppressed: false }));
  return {
    label: over.key, unit: "people", formula: "People employed on the last day of the month.", proxy: false,
    value: 111, n: 111, suppressed: false, previous_year: { month: "2025-10", value: 99, suppressed: false }, change: 12, trend,
    ...over,
  };
}

export const indicators = (
  list: Indicator[],
  scope: IndicatorsView["scope"] = { kind: "company", department_id: null },
  output: IndicatorsView["output"] = null,
): IndicatorsView => ({
  month: "2026-10", scope, min_group_size: 5, indicators: list, output,
});

export const hiddenIndicator = (key: string, label: string): Indicator =>
  indicator({
    key, label, value: null, n: null, suppressed: true, change: null,
    previous_year: { month: "2025-10", value: null, suppressed: true },
    trend: months(12).map((month) => ({ month, value: null, suppressed: true })),
  });

export const breakdown = (cells: BreakdownView["cells"]): BreakdownView => ({
  key: "headcount", label: "Headcount", unit: "people", formula: "People employed on the last day of the month.", by: "department",
  month: "2026-10", min_group_size: 5, total: { department_id: null, label: "Company", value: 240, n: 240, suppressed: false }, cells,
});

export const department = (id: number, name: string) => ({ id, name, code: name.slice(0, 3).toUpperCase() });

export function forecast(over: Partial<ForecastView> = {}): ForecastView {
  const hist = months(24, 2026, 10).map((month, i) => ({ month, value: 200 + i, filled: false }));
  const fc = months(12, 2027, 10).map((month, i) => ({ month, value: 225 + i, lower: 222 + i - i / 2, upper: 228 + i + i / 2 }));
  return {
    target: "headcount", department_id: null, horizon: 12, method: "holt", requested_method: "auto", as_of: "2026-10-31",
    history: hist, forecast: fc,
    mape: {
      moving_average: { value: 3.9, used: 6, skipped_zero: 0, reason: null },
      holt: { value: 2.4, used: 6, skipped_zero: 0, reason: null },
    },
    fit: { alpha: 0.5, beta: 0.2, sigma: 1.2, holdout_months: 6, n_history: 36 },
    interval_note: "Approximate 95% range. It is not a guarantee.", filled_months: [],
    planning: {
      growth_pct: 8, forecast_headcount_end: 236, required_headcount: 254.9, staffing_gap: 18.9, absenteeism_pct: 2.5,
      capacity_hours: months(12, 2027, 10).map((month) => ({ month, hours: 36000 })),
      personnel_cost: months(12, 2027, 10).map((month) => ({ month, value: 5_200_000 })),
    },
    notes: ["Capacity assumes 160 hours per full-time equivalent each month."], data_label: "synthetic",
    ...over,
  };
}

export const savedForecast = (id: number, name: string, over: Partial<SavedForecast> = {}): SavedForecast => ({
  ...forecast(), id, name, created_at: "2026-11-20T09:00:00Z", created_by_user_id: 1, already_saved: false, ...over,
});

export function scenarioResult(over: Partial<ScenarioResult> = {}): ScenarioResult {
  const mk = (cost: number, head: number) => months(12, 2027, 10).map((month, i) => ({ month, headcount: head + i, fte: head, cost: cost + i * 1000, capacity_hours: 30000, one_off_cost: 0 }));
  const totals = (h: number, c: number) => ({ headcount_end: h, fte_end: h, cost_month_12: c, cost_12_months: c * 12, capacity_12_months: 360000, one_off_total: 0 });
  return {
    first_month: "2026-11", start: { headcount: 240, fte: 236, monthly_cost: 5_000_000 },
    baseline: { series: mk(5_000_000, 240), totals: totals(235, 5_000_000) },
    scenario: { series: mk(5_100_000, 250), totals: totals(253, 5_100_000) },
    deltas: { headcount_end: 18, fte_end: 18, cost_month_12: 100_000, cost_12_months: 4_120_000, capacity_12_months: 12000, one_off_total: 0 },
    departments: [
      { department_id: 1, name: "Engineering", suppressed: false, start_headcount: 60, start_monthly_cost: 1_500_000, turnover_pct: 9, absenteeism_pct: 2, baseline_end_headcount: 57, scenario_end_headcount: 75, baseline_end_cost: 1_500_000, scenario_end_cost: 1_800_000 },
      { department_id: 2, name: "Legal", suppressed: true, start_headcount: null, start_monthly_cost: null, turnover_pct: null, absenteeism_pct: null, baseline_end_headcount: null, scenario_end_headcount: null, baseline_end_cost: null, scenario_end_cost: null },
    ],
    events: [], warnings: [], assumptions: ["A raise does not change turnover in this model."],
    ...over,
  };
}

export const scenarioListItem = (id: number, name: string, over: Partial<ScenarioListItem> = {}): ScenarioListItem => ({
  id, name, as_of: "2026-11-24", owner_user_id: 1, owner_name: "Selin Aydin", updated_at: "2026-11-24T10:00:00Z", can_edit: true,
  lever_kinds: ["hiring"], headcount_delta: 18, cost_delta: 4_120_000, ...over,
});

export const scenario = (id: number, name: string, over: Partial<Scenario> = {}): Scenario => ({
  id, name, levers: { hiring: [{ department_id: 1, month: 2, count: 4, annual_cost_per_hire: 600000 }] }, result: scenarioResult(),
  as_of: "2026-11-24", owner_user_id: 1, owner_name: "Selin Aydin", created_at: "2026-11-24T10:00:00Z", updated_at: "2026-11-24T10:00:00Z", can_edit: true,
  ...over,
});

export const modelRun = (id: number, over: Partial<ModelRun> = {}): ModelRun => ({
  id, status: "candidate", algorithm: "logistic_regression", data_label: "synthetic", n_train: 900, n_test: 300, threshold: 0.31,
  metrics: { auc: 0.74, accuracy: 0.81, precision: 0.42, recall: 0.58, f1: 0.49, base_rate: 0.12, positives: 140, train_rows: 900, train_positives: 105, epochs: 120 },
  coefficients: [
    { feature: "tenure_months", label: "Months in the company", coefficient: -0.62, odds_ratio_per_sd: 0.54 },
    { feature: "unplanned_absence_days_12m", label: "Unplanned absence days", coefficient: 0.31, odds_ratio_per_sd: 1.36 },
  ],
  model_card: {
    purpose: "Show HR which groups may need attention. It does not decide anything.",
    features: [{ key: "tenure_months", label: "Months in the company" }],
    excluded_data: ["Age", "Gender"], label: "Logistic regression, trained on synthetic data", limits: ["Tenure can relate to age."], data_label: "synthetic",
  },
  trained_at: "2026-11-25T08:00:00Z", trained_by_user_id: 1, activated_at: null,
  notice: "Trained on synthetic demo data. These numbers say nothing about real people.",
  ...over,
});

export const riskSummary = (over: Partial<RiskSummary> = {}): RiskSummary => ({
  by: "department", model_run_id: 3, min_group_size: 5,
  total: { department_id: null, label: "Company", n: 240, mean_risk: 0.12, high_risk_share: 0.1, suppressed: false },
  cells: [
    { department_id: 1, label: "Engineering", n: 60, mean_risk: 0.14, high_risk_share: 0.12, suppressed: false },
    { department_id: 2, label: "Legal", n: null, mean_risk: null, high_risk_share: null, suppressed: true },
  ],
  notice: "Trained on synthetic demo data. These numbers say nothing about real people.", ...over,
});

export const riskPage = (over: Partial<RiskScorePage> = {}): RiskScorePage => ({
  model_run_id: 3, total: 2, limit: 25, offset: 0,
  items: [
    { employee_id: 11, name: "Ece Yildiz", department_id: 1, probability: 0.42, band: "high", top_factor: { feature: "tenure_months", label: "Months in the company", contribution: 0.4, text: "Short time in the company raises the score." } },
    { employee_id: 12, name: "Can Demir", department_id: 1, probability: 0.05, band: "low", top_factor: null },
  ],
  notice: "Trained on synthetic demo data. These numbers say nothing about real people.",
  human_decision: "This score is decision support only. It never triggers an action. An HR admin reviews it and decides.", ...over,
});

export const riskDetail = (over: Partial<RiskScoreDetail> = {}): RiskScoreDetail => ({
  employee_id: 11, name: "Ece Yildiz", department_id: 1, probability: 0.42, band: "high",
  factors: [
    { feature: "tenure_months", label: "Months in the company", contribution: 0.4, text: "Short time in the company raises the score." },
    { feature: "compa_ratio", label: "Pay compared with the grade", contribution: 0.2, text: "Pay below the grade midpoint raises the score." },
    { feature: "last_rating", label: "Last review rating", contribution: -0.1, text: "A high last rating lowers the score." },
  ],
  suggested_action: "Talk with the person's manager about development.", model_run_id: 3, model_auc: 0.74, reviews: [],
  notice: "Trained on synthetic demo data. These numbers say nothing about real people.",
  human_decision: "This score is decision support only. It never triggers an action. An HR admin reviews it and decides.",
  fairness_note: "The model never uses age, gender, nationality, health, family or other protected data.", ...over,
});

export const skillSupply = (over: Partial<SkillSupply> = {}): SkillSupply => ({
  scope: { kind: "company", department_id: null }, min_group_size: 5, level: 3,
  skills: [{ key: "python", name: "Python" }, { key: "sql", name: "SQL" }],
  groups: [
    { department_id: 1, label: "Engineering", headcount: 60, suppressed: false, cells: [{ skill_key: "python", holders: 30, share: 50, mean_level: 3.2 }, { skill_key: "sql", holders: 30, share: 50, mean_level: 2.8 }] },
    { department_id: 2, label: "Legal", headcount: null, suppressed: true, cells: [{ skill_key: "python", holders: null, share: null, mean_level: null }, { skill_key: "sql", holders: null, share: null, mean_level: null }] },
  ],
  ...over,
});

export const skillGaps = (over: Partial<SkillGaps> = {}): SkillGaps => ({
  scope: { kind: "company", department_id: null }, min_group_size: 5,
  gaps: [
    { department_id: 1, department_name: "Engineering", skill_key: "python", skill_name: "Python", target_level: 3, target_share: 60, suppressed: false, headcount: 60, holders: 30, actual_share: 50, gap_pp: 10, people_short: 6, coverage: 0.83, critical: false },
    { department_id: 1, department_name: "Engineering", skill_key: "sql", skill_name: "SQL", target_level: 3, target_share: 40, suppressed: false, headcount: 60, holders: 30, actual_share: 50, gap_pp: -10, people_short: 0, coverage: 1, critical: false },
    { department_id: 2, department_name: "Legal", skill_key: "python", skill_name: "Python", target_level: 3, target_share: 20, suppressed: true, headcount: null, holders: null, actual_share: null, gap_pp: null, people_short: null, coverage: null, critical: null },
  ],
  ...over,
});

export const roleCoverage = (over: Partial<RoleCoverage> = {}): RoleCoverage => ({
  min_group_size: 5, headcount: 240, ready_from: 80, development_from: 60,
  roles: [
    { role_key: "data_analyst", title: "Data analyst", total: 240, ready: { count: 12, suppressed: false }, development: { count: 30, suppressed: false }, rest: { count: 198, suppressed: false } },
    { role_key: "legal_counsel", title: "Legal counsel", total: null, ready: { count: null, suppressed: true }, development: { count: 7, suppressed: false }, rest: { count: null, suppressed: true } },
  ],
  ...over,
});

export const employeeMatches = (over: Partial<EmployeeMatches> = {}): EmployeeMatches => ({
  employee_id: 11, employee_name: "Ece Yildiz", job_title: "Analyst",
  matches: [
    {
      role_key: "data_analyst", title: "Data analyst", score: 82.5, band: "ready", explanation: "Matches 4 of 5 required skills.",
      skills: [
        { skill_key: "python", skill_name: "Python", required: 3, actual: 3, weight: 3, max_points: 30, points: 30, gap: 0 },
        { skill_key: "sql", skill_name: "SQL", required: 4, actual: 2, weight: 2, max_points: 20, points: 10, gap: 2 },
      ],
      courses: [{ course_key: "sql_adv", title: "Advanced SQL", hours: 12, target_level: 4, skill_key: "sql", skill_name: "SQL", gap: 2 }],
    },
  ],
  ...over,
});
