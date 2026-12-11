/**
 * Module 3 people analytics API client (WP-3e).
 * One function per endpoint, using `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

export const ANALYTICS_BASE = "/api/v1/analytics";

// Dashboard (3.1)
export type IndicatorsView = Schemas["IndicatorsOut"];
export type Indicator = Schemas["IndicatorOut"];
export type IndicatorPoint = Schemas["PointOut"];
export type BreakdownView = Schemas["BreakdownOut"];
export type BreakdownCell = Schemas["CellOut"];
export type OutputSection = Schemas["OutputSectionOut"];
export type OutputMeasure = Schemas["OutputMeasureOut"];
export type OutputPoint = Schemas["OutputPointOut"];
export type OutputBreakdown = Schemas["OutputBreakdownOut"];
export type OutputEntry = Schemas["OutputEntryOut"];
export type OutputEntryInput = Schemas["OutputEntryIn"];
// Planning (3.2)
export type ForecastInput = Schemas["ForecastIn"];
export type ForecastSaveInput = Schemas["ForecastSaveIn"];
export type ForecastView = Schemas["ForecastOut"];
export type SavedForecast = Schemas["SavedForecastOut"];
export type ForecastListItem = Schemas["ForecastListItemOut"];
// Scenarios (3.5)
export type Levers = Schemas["LeversIn"];
export type HirePlan = Schemas["HirePlanIn"];
export type Restructuring = Schemas["RestructuringIn"];
export type Compensation = Schemas["CompensationIn"];
export type ScenarioResult = Schemas["ScenarioResultOut"];
export type ScenarioRun = Schemas["ScenarioRunOut"];
export type SeriesPoint = Schemas["SeriesPointOut"];
export type Scenario = Schemas["ScenarioOut"];
export type ScenarioListItem = Schemas["ScenarioListItemOut"];
export type Comparison = Schemas["ComparisonOut"];
// Attrition (3.3)
export type ModelRun = Schemas["AttritionModelRunOut"];
export type ModelDetail = Schemas["AttritionModelDetailOut"];
export type Fairness = Schemas["AttritionFairnessOut"];
export type FairnessDimension = Schemas["FairnessDimensionOut"];
export type AgeAudit = Schemas["AgeAuditOut"];
export type Activation = Schemas["AttritionActivationOut"];
export type RiskSummary = Schemas["RiskSummaryOut"];
export type RiskSummaryCell = Schemas["RiskSummaryCellOut"];
export type RiskScorePage = Schemas["RiskScorePageOut"];
export type RiskScoreRow = Schemas["RiskScoreRowOut"];
export type RiskScoreDetail = Schemas["RiskScoreDetailOut"];
export type RiskFactor = Schemas["RiskFactorOut"];
export type RiskReview = Schemas["RiskReviewOut"];
export type RiskReviewInput = Schemas["RiskReviewIn"];
// Skills (3.4)
export type SkillSupply = Schemas["SupplyOut"];
export type SkillGaps = Schemas["GapsOut"];
export type SkillGap = Schemas["GapOut"];
export type SkillTargets = Schemas["TargetsOut"];
export type SkillTargetsInput = Schemas["TargetsIn"];
export type RoleCoverage = Schemas["CoverageOut"];
export type EmployeeMatches = Schemas["MatchesOut"];

export type Band = "low" | "medium" | "high";

const A = ANALYTICS_BASE;

export const analyticsApi = {
  // Dashboard
  indicators: (query: { department_id?: number; month?: string; trend_months?: number }) =>
    request<IndicatorsView>("GET", `${A}/indicators`, { query }),
  breakdown: (key: string, query: { month?: string } = {}) =>
    request<BreakdownView>("GET", `${A}/indicators/${encodeURIComponent(key)}/breakdown`, { query: { by: "department", ...query } }),

  // Output per FTE: HR enters work output, the dashboard divides it by the month's FTE
  outputBreakdown: (measure: string, query: { month?: string } = {}) =>
    request<OutputBreakdown>("GET", `${A}/output-per-fte/breakdown`, { query: { measure, ...query } }),
  outputEntries: () => request<OutputEntry[]>("GET", `${A}/output-entries`),
  saveOutputEntry: (body: OutputEntryInput) => request<OutputEntry>("POST", `${A}/output-entries`, { body }),
  correctOutputEntry: (id: number, value: number | string) =>
    request<OutputEntry>("PUT", `${A}/output-entries/${id}`, { body: { value } }),
  deleteOutputEntry: (id: number) => request<void>("DELETE", `${A}/output-entries/${id}`),

  // Planning
  previewForecast: (body: ForecastInput) => request<ForecastView>("POST", `${A}/forecasts/preview`, { body }),
  saveForecast: (body: ForecastSaveInput) => request<SavedForecast>("POST", `${A}/forecasts`, { body }),
  forecasts: () => request<ForecastListItem[]>("GET", `${A}/forecasts`),
  forecast: (id: number) => request<SavedForecast>("GET", `${A}/forecasts/${id}`),

  // Scenarios
  simulate: (levers: Levers) => request<ScenarioResult>("POST", `${A}/scenarios/simulate`, { body: { levers } }),
  saveScenario: (name: string, levers: Levers) => request<Scenario>("POST", `${A}/scenarios`, { body: { name, levers } }),
  updateScenario: (id: number, name: string, levers: Levers) =>
    request<Scenario>("PUT", `${A}/scenarios/${id}`, { body: { name, levers } }),
  deleteScenario: (id: number) => request<void>("DELETE", `${A}/scenarios/${id}`),
  scenarios: () => request<ScenarioListItem[]>("GET", `${A}/scenarios`),
  scenario: (id: number) => request<Scenario>("GET", `${A}/scenarios/${id}`),
  compareScenarios: (ids: number[]) => request<Comparison>("GET", `${A}/scenarios/compare`, { query: { ids: ids.join(",") } }),

  // Attrition
  models: () => request<ModelRun[]>("GET", `${A}/attrition/models`),
  modelDetail: (id: number) => request<ModelDetail>("GET", `${A}/attrition/models/${id}`),
  trainModel: () => request<ModelRun>("POST", `${A}/attrition/models`),
  activateModel: (id: number) => request<Activation>("POST", `${A}/attrition/models/${id}/activate`),
  deactivateModel: (id: number) => request<ModelRun>("POST", `${A}/attrition/models/${id}/deactivate`),
  riskSummary: () => request<RiskSummary>("GET", `${A}/attrition/summary`, { query: { by: "department" } }),
  riskScores: (query: { department_id?: number; band?: Band; limit: number; offset: number }) =>
    request<RiskScorePage>("GET", `${A}/attrition/scores`, { query }),
  riskScore: (employeeId: number) => request<RiskScoreDetail>("GET", `${A}/attrition/scores/${employeeId}`),
  addRiskReview: (employeeId: number, body: RiskReviewInput) =>
    request<RiskReview>("POST", `${A}/attrition/scores/${employeeId}/reviews`, { body }),

  // Skills
  skillSupply: (query: { department_id?: number } = {}) => request<SkillSupply>("GET", `${A}/skills/supply`, { query }),
  skillGaps: (query: { department_id?: number } = {}) => request<SkillGaps>("GET", `${A}/skills/gaps`, { query }),
  saveSkillTargets: (body: SkillTargetsInput) => request<SkillTargets>("PUT", `${A}/skills/targets`, { body }),
  roleCoverage: () => request<RoleCoverage>("GET", `${A}/skills/role-coverage`),
  employeeMatches: (employeeId: number) => request<EmployeeMatches>("GET", `${A}/skills/employees/${employeeId}/matches`),
};
