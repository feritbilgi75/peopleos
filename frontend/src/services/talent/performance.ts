/**
 * Module 2 performance API client. Owner: WP-2c.
 * One function per endpoint, built on `request` from "@/services/api".
 * Types come from api.gen.ts (scripts/export_openapi.sh); do not write them by hand.
 */
import { request, type Schemas } from "@/services/api";

export const PERFORMANCE_BASE = "/api/v1/talent/performance";

export type Cycle = Schemas["CycleView"];
export type CycleInput = Schemas["CycleIn"];
export type CycleStatus = Schemas["CycleStatusIn"]["status"];
export type Goal = Schemas["GoalView"];
export type GoalTree = Schemas["GoalTreeView"];
export type GoalDetail = Schemas["GoalDetailView"];
export type GoalInput = Schemas["GoalIn"];
export type GoalChanges = Schemas["GoalPatch"];
export type Checkin = Schemas["CheckinView"];
export type Competency = Schemas["CompetencyView"];
export type ScaleStep = Schemas["ScaleView"];
export type Review = Schemas["ReviewView"];
export type ReviewResult = Schemas["ResultView"];
export type ReviewInput = Schemas["ReviewWriteIn"];
export type MyReview = Schemas["MyReviewView"];
export type EmployeeReview = Schemas["EmployeeReviewView"];
export type TeamReviews = Schemas["TeamReviewsView"];
export type TeamReviewRow = Schemas["TeamReviewRow"];
export type ReviewOverview = Schemas["OverviewPage"];
export type OverviewRow = Schemas["OverviewRow"];
export type PendingRequest = Schemas["PendingRequestView"];
export type SentRequest = Schemas["SentRequestView"];
export type Summary360 = Schemas["Summary360View"];
export type Note = Schemas["NoteView"];
export type NotePage = Schemas["NotePage"];
export type NoteBox = "received" | "sent" | "team" | "shared";

const B = PERFORMANCE_BASE;

export const performanceApi = {
  cycles: () => request<Cycle[]>("GET", `${B}/cycles`),
  createCycle: (body: CycleInput) => request<Cycle>("POST", `${B}/cycles`, { body }),
  setCycleStatus: (cycleId: number, status: CycleStatus) =>
    request<Cycle>("POST", `${B}/cycles/${cycleId}/status`, { body: { status } }),

  goalTree: (cycleId: number, employeeId?: number) =>
    request<GoalTree>("GET", `${B}/goals/tree`, { query: { cycle_id: cycleId, employee_id: employeeId } }),
  goal: (goalId: number) => request<GoalDetail>("GET", `${B}/goals/${goalId}`),
  createGoal: (body: GoalInput) => request<Goal>("POST", `${B}/goals`, { body }),
  updateGoal: (goalId: number, body: GoalChanges) => request<Goal>("PATCH", `${B}/goals/${goalId}`, { body }),
  checkIn: (goalId: number, value: number, note?: string) =>
    request<Goal>("POST", `${B}/goals/${goalId}/checkins`, { body: { value, note: note || null } }),

  myReview: (cycleId: number) => request<MyReview>("GET", `${B}/reviews/${cycleId}/self`),
  saveMyReview: (cycleId: number, body: ReviewInput) =>
    request<MyReview>("PUT", `${B}/reviews/${cycleId}/self`, { body }),
  teamReviews: (cycleId: number) => request<TeamReviews>("GET", `${B}/reviews/${cycleId}/team`),
  reviewOverview: (cycleId: number, query: { department_id?: number; q?: string; limit: number; offset: number }) =>
    request<ReviewOverview>("GET", `${B}/reviews/${cycleId}/all`, { query }),
  employeeReview: (cycleId: number, employeeId: number) =>
    request<EmployeeReview>("GET", `${B}/reviews/${cycleId}/employees/${employeeId}`),
  saveManagerReview: (cycleId: number, employeeId: number, body: ReviewInput) =>
    request<EmployeeReview>("PUT", `${B}/reviews/${cycleId}/employees/${employeeId}`, { body }),
  calibrate: (cycleId: number, employeeId: number, overall: number, note: string) =>
    request<EmployeeReview>("POST", `${B}/reviews/${cycleId}/employees/${employeeId}/calibrate`, {
      body: { overall, note },
    }),

  requestFeedback: (body: {
    cycle_id: number;
    subject_employee_id?: number | null;
    provider_employee_ids: number[];
    due_on?: string | null;
  }) => request<{ created: number }>("POST", `${B}/feedback/requests`, { body }),
  requestsToAnswer: () => request<PendingRequest[]>("GET", `${B}/feedback/requests/mine`),
  requestsSent: () => request<SentRequest[]>("GET", `${B}/feedback/requests/sent`),
  respond: (requestId: number, ratings: Record<string, number>, comments?: string) =>
    request<void>("POST", `${B}/feedback/requests/${requestId}/respond`, {
      body: { ratings, comments: comments || null },
    }),
  summary360: (cycleId: number, employeeId: number) =>
    request<Summary360>("GET", `${B}/feedback/360/${cycleId}/${employeeId}`),

  createNote: (body: { to_employee_id: number; text: string; visibility: "private" | "shared"; kind: "note" | "recognition" }) =>
    request<Note>("POST", `${B}/feedback/notes`, { body }),
  notes: (box: NoteBox, limit = 30, offset = 0) =>
    request<NotePage>("GET", `${B}/feedback/notes`, { query: { box, limit, offset } }),
};
