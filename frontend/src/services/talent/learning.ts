/**
 * Module 2 learning API client. Owner: WP-2d.
 * One function per endpoint, built on `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

export const LEARNING_BASE = "/api/v1/talent/learning";

export type Skill = Schemas["SkillView"];
export type Course = Schemas["CourseView"];
export type CourseInput = Schemas["CourseIn"];
export type CourseCreateInput = Schemas["CourseCreateIn"];
export type Program = Schemas["ProgramView"];
export type ProgramInput = Schemas["ProgramIn"];
export type ProgramCreateInput = Schemas["ProgramCreateIn"];
export type Enrolment = Schemas["EnrolmentView"];
export type EnrolResult = Schemas["EnrolResult"];
export type EmployeeSkill = Schemas["EmployeeSkillView"];
export type Assessment = Schemas["AssessmentView"];
export type AssessmentResult = Schemas["AssessmentResult"];
export type AssessmentInput = Schemas["AssessmentIn"];
export type Step = Schemas["StepView"];
export type Gaps = Schemas["GapsView"];
export type Gap = Schemas["GapView"];
export type Recommendations = Schemas["RecommendationsView"];
export type Suggestion = Schemas["SuggestionView"];
export type CertType = Schemas["CertTypeView"];
export type CertTypeInput = Schemas["CertTypeIn"];
export type Certification = Schemas["CertificationView"];
export type CertificationInput = Schemas["CertificationIn"];
export type Team = Schemas["TeamView"];
export type TeamMember = Schemas["TeamMemberView"];
export type TeamGap = Schemas["TeamGapView"];

export type CertScope = "me" | "team" | "all";
export type CertStatus = "valid" | "expiring" | "expired" | "revoked";

const base = (employeeId: number) => `${LEARNING_BASE}/employees/${employeeId}`;

export const learningApi = {
  skills: () => request<Skill[]>("GET", `${LEARNING_BASE}/skills`),
  steps: () => request<Step[]>("GET", `${LEARNING_BASE}/steps`),

  courses: (query: { q?: string; skill_key?: string } = {}) =>
    request<Course[]>("GET", `${LEARNING_BASE}/courses`, { query }),
  createCourse: (body: CourseCreateInput) =>
    request<Course>("POST", `${LEARNING_BASE}/courses`, { body }),
  updateCourse: (key: string, body: CourseInput) =>
    request<Course>("PUT", `${LEARNING_BASE}/courses/${key}`, { body }),
  programs: () => request<Program[]>("GET", `${LEARNING_BASE}/programs`),
  createProgram: (body: ProgramCreateInput) =>
    request<Program>("POST", `${LEARNING_BASE}/programs`, { body }),
  updateProgram: (key: string, body: ProgramInput) =>
    request<Program>("PUT", `${LEARNING_BASE}/programs/${key}`, { body }),

  enrolments: (employeeId?: number) =>
    request<Enrolment[]>("GET", `${LEARNING_BASE}/enrolments`, { query: { employee_id: employeeId } }),
  enrol: (body: { employee_id?: number; course_key?: string; program_key?: string }) =>
    request<EnrolResult>("POST", `${LEARNING_BASE}/enrolments`, { body }),
  complete: (id: number, outcome: "pass" | "fail") =>
    request<Enrolment>("POST", `${LEARNING_BASE}/enrolments/${id}/complete`, { body: { outcome } }),
  withdraw: (id: number) => request<Enrolment>("POST", `${LEARNING_BASE}/enrolments/${id}/withdraw`),

  assess: (body: AssessmentInput) =>
    request<AssessmentResult>("POST", `${LEARNING_BASE}/assessments`, { body }),
  employeeSkills: (employeeId: number) => request<EmployeeSkill[]>("GET", `${base(employeeId)}/skills`),
  assessments: (employeeId: number) => request<Assessment[]>("GET", `${base(employeeId)}/assessments`),
  gaps: (employeeId: number, stepId?: number) =>
    request<Gaps>("GET", `${base(employeeId)}/gaps`, { query: { step_id: stepId } }),
  recommendations: (employeeId: number, stepId?: number) =>
    request<Recommendations>("GET", `${base(employeeId)}/recommendations`, { query: { step_id: stepId } }),
  team: () => request<Team>("GET", `${LEARNING_BASE}/team`),

  certTypes: () => request<CertType[]>("GET", `${LEARNING_BASE}/certification-types`),
  createCertType: (body: CertTypeInput) =>
    request<CertType>("POST", `${LEARNING_BASE}/certification-types`, { body }),
  certifications: (query: { scope?: CertScope; status?: CertStatus; employee_id?: number } = {}) =>
    request<Certification[]>("GET", `${LEARNING_BASE}/certifications`, { query }),
  recordCertification: (body: CertificationInput) =>
    request<Certification>("POST", `${LEARNING_BASE}/certifications`, { body }),
  revokeCertification: (id: number) =>
    request<Certification>("POST", `${LEARNING_BASE}/certifications/${id}/revoke`),
};
