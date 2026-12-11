import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Outlet, createBrowserRouter, useLocation, type RouteObject } from "react-router";
import { useAuth, type Permission } from "./auth";
import { AppShell } from "@/layouts/AppShell";
import { LoginPage } from "@/features/auth/LoginPage";
import { ActivatePage } from "@/features/auth/ActivatePage";
import { OverviewPage } from "@/features/overview/OverviewPage";
import { ForbiddenPage, NotFoundPage } from "@/features/modules/StatusPages";
import { Skeleton } from "@/components/ui/States";

// Route-level code splitting: pages load on first visit.
const DirectoryPage = lazy(() => import("@/features/directory/DirectoryPage").then((m) => ({ default: m.DirectoryPage })));
const AuditPage = lazy(() => import("@/features/audit/AuditPage").then((m) => ({ default: m.AuditPage })));
const SystemPage = lazy(() => import("@/features/system/SystemPage").then((m) => ({ default: m.SystemPage })));
const ModulePage = lazy(() => import("@/features/modules/ModulePage").then((m) => ({ default: m.ModulePage })));
// Module 4 — HR experience & automation
const CopilotPage = lazy(() => import("@/features/copilot/CopilotPage").then((m) => ({ default: m.CopilotPage })));
const RequestsPage = lazy(() => import("@/features/requests/RequestsPage").then((m) => ({ default: m.RequestsPage })));
const NewRequestPage = lazy(() => import("@/features/requests/NewRequestPage").then((m) => ({ default: m.NewRequestPage })));
const RequestDetailPage = lazy(() => import("@/features/requests/RequestDetailPage").then((m) => ({ default: m.RequestDetailPage })));
const ApprovalsPage = lazy(() => import("@/features/requests/ApprovalsPage").then((m) => ({ default: m.ApprovalsPage })));
const PoliciesPage = lazy(() => import("@/features/policies/PoliciesPage").then((m) => ({ default: m.PoliciesPage })));
const PolicyPage = lazy(() => import("@/features/policies/PoliciesPage").then((m) => ({ default: m.PolicyPage })));
const SurveysPage = lazy(() => import("@/features/engagement/SurveysPage").then((m) => ({ default: m.SurveysPage })));
const SurveyRespondPage = lazy(() => import("@/features/engagement/SurveysPage").then((m) => ({ default: m.SurveyRespondPage })));
const SurveyResultsPage = lazy(() => import("@/features/engagement/SurveysPage").then((m) => ({ default: m.SurveyResultsPage })));
const RecognitionPage = lazy(() => import("@/features/engagement/RecognitionPage").then((m) => ({ default: m.RecognitionPage })));
const GrowthPage = lazy(() => import("@/features/growth/GrowthPage").then((m) => ({ default: m.GrowthPage })));
const TalentPage = lazy(() => import("@/features/talent/TalentPage").then((m) => ({ default: m.TalentPage })));
const RequestTypesPage = lazy(() => import("@/features/admin/RequestTypesPage").then((m) => ({ default: m.RequestTypesPage })));
// Module 1 — Core HR
const HirePage = lazy(() => import("@/features/people/HirePage").then((m) => ({ default: m.HirePage })));
const EmployeeFilePage = lazy(() => import("@/features/people/EmployeeFilePage").then((m) => ({ default: m.EmployeeFilePage })));
const OrgPage = lazy(() => import("@/features/org/OrgPage").then((m) => ({ default: m.OrgPage })));
const PositionsPage = lazy(() => import("@/features/org/PositionsPage").then((m) => ({ default: m.PositionsPage })));
const HeadcountPage = lazy(() => import("@/features/org/HeadcountPage").then((m) => ({ default: m.HeadcountPage })));
const MyTimePage = lazy(() => import("@/features/time/MyTimePage").then((m) => ({ default: m.MyTimePage })));
const TeamTimePage = lazy(() => import("@/features/time/TeamTimePage").then((m) => ({ default: m.TeamTimePage })));
const MyLeavePage = lazy(() => import("@/features/time/MyLeavePage").then((m) => ({ default: m.MyLeavePage })));
const AbsencesPage = lazy(() => import("@/features/time/AbsencesPage").then((m) => ({ default: m.AbsencesPage })));
const LeaveAdminPage = lazy(() => import("@/features/time/LeaveAdminPage").then((m) => ({ default: m.LeaveAdminPage })));
const RunsPage = lazy(() => import("@/features/payroll/RunsPage").then((m) => ({ default: m.RunsPage })));
const RunDetailPage = lazy(() => import("@/features/payroll/RunDetailPage").then((m) => ({ default: m.RunDetailPage })));
const StatutoryReportPage = lazy(() => import("@/features/payroll/StatutoryReportPage").then((m) => ({ default: m.StatutoryReportPage })));
const BenefitsPage = lazy(() => import("@/features/payroll/BenefitsPage").then((m) => ({ default: m.BenefitsPage })));
const BankChangesPage = lazy(() => import("@/features/payroll/BankChangesPage").then((m) => ({ default: m.BankChangesPage })));
const MyHrPage = lazy(() => import("@/features/me/MyHrPage").then((m) => ({ default: m.MyHrPage })));
const ProfileChangesPage = lazy(() => import("@/features/me/ProfileChangesPage").then((m) => ({ default: m.ProfileChangesPage })));
const MyProfilePage = lazy(() => import("@/features/me/MyProfilePage").then((m) => ({ default: m.MyProfilePage })));
const MyDocumentsPage = lazy(() => import("@/features/me/MyDocumentsPage").then((m) => ({ default: m.MyDocumentsPage })));
const MyPayslipsPage = lazy(() => import("@/features/me/MyPayslipsPage").then((m) => ({ default: m.MyPayslipsPage })));
const MyTeamPage = lazy(() => import("@/features/me/MyTeamPage").then((m) => ({ default: m.MyTeamPage })));
// Module 2 — Talent
const RecruitingPage = lazy(() => import("@/features/recruiting/RecruitingPage").then((m) => ({ default: m.RecruitingPage })));
const NewRequisitionPage = lazy(() => import("@/features/recruiting/NewRequisitionPage").then((m) => ({ default: m.NewRequisitionPage })));
const RequisitionPage = lazy(() => import("@/features/recruiting/RequisitionPage").then((m) => ({ default: m.RequisitionPage })));
const ApplicationPage = lazy(() => import("@/features/recruiting/ApplicationPage").then((m) => ({ default: m.ApplicationPage })));
const CandidatesPage = lazy(() => import("@/features/recruiting/CandidatesPage").then((m) => ({ default: m.CandidatesPage })));
const InterviewsPage = lazy(() => import("@/features/recruiting/InterviewsPage").then((m) => ({ default: m.InterviewsPage })));
const LifecyclePage = lazy(() => import("@/features/lifecycle/LifecyclePage").then((m) => ({ default: m.LifecyclePage })));
const LifecycleTasksPage = lazy(() => import("@/features/lifecycle/LifecycleTasksPage").then((m) => ({ default: m.LifecycleTasksPage })));
const LifecycleCasePage = lazy(() => import("@/features/lifecycle/LifecycleCasePage").then((m) => ({ default: m.LifecycleCasePage })));
const ChecklistsAdminPage = lazy(() => import("@/features/lifecycle/ChecklistsAdminPage").then((m) => ({ default: m.ChecklistsAdminPage })));
const PerformancePage = lazy(() => import("@/features/performance/PerformancePage").then((m) => ({ default: m.PerformancePage })));
const TeamReviewsPage = lazy(() => import("@/features/performance/TeamReviewsPage").then((m) => ({ default: m.TeamReviewsPage })));
const ReviewCyclePage = lazy(() => import("@/features/performance/ReviewCyclePage").then((m) => ({ default: m.ReviewCyclePage })));
const FeedbackPage = lazy(() => import("@/features/performance/FeedbackPage").then((m) => ({ default: m.FeedbackPage })));
const ReviewCyclesAdminPage = lazy(() => import("@/features/performance/ReviewCyclesAdminPage").then((m) => ({ default: m.ReviewCyclesAdminPage })));
const LearningPage = lazy(() => import("@/features/learning/LearningPage").then((m) => ({ default: m.LearningPage })));
const MyLearningPage = lazy(() => import("@/features/learning/MyLearningPage").then((m) => ({ default: m.MyLearningPage })));
const TeamLearningPage = lazy(() => import("@/features/learning/TeamLearningPage").then((m) => ({ default: m.TeamLearningPage })));
const CertificationsPage = lazy(() => import("@/features/learning/CertificationsPage").then((m) => ({ default: m.CertificationsPage })));
const CoursesAdminPage = lazy(() => import("@/features/learning/CoursesAdminPage").then((m) => ({ default: m.CoursesAdminPage })));
const CareersPage = lazy(() => import("@/features/careers/CareersPage").then((m) => ({ default: m.CareersPage })));
const OpeningsPage = lazy(() => import("@/features/careers/OpeningsPage").then((m) => ({ default: m.OpeningsPage })));
const PotentialPage = lazy(() => import("@/features/careers/PotentialPage").then((m) => ({ default: m.PotentialPage })));
const SuccessionPage = lazy(() => import("@/features/careers/SuccessionPage").then((m) => ({ default: m.SuccessionPage })));
// Module 3 — People analytics
const IndicatorsPage = lazy(() => import("@/features/analytics/IndicatorsPage").then((m) => ({ default: m.IndicatorsPage })));
const IndicatorPage = lazy(() => import("@/features/analytics/IndicatorPage").then((m) => ({ default: m.IndicatorPage })));
const ForecastPage = lazy(() => import("@/features/analytics/ForecastPage").then((m) => ({ default: m.ForecastPage })));
const AttritionPage = lazy(() => import("@/features/analytics/AttritionPage").then((m) => ({ default: m.AttritionPage })));
const AttritionModelsPage = lazy(() => import("@/features/analytics/AttritionModelsPage").then((m) => ({ default: m.AttritionModelsPage })));
const AttritionEmployeePage = lazy(() => import("@/features/analytics/AttritionEmployeePage").then((m) => ({ default: m.AttritionEmployeePage })));
const SkillsIntelligencePage = lazy(() => import("@/features/analytics/SkillsIntelligencePage").then((m) => ({ default: m.SkillsIntelligencePage })));
const EmployeeMatchesPage = lazy(() => import("@/features/analytics/EmployeeMatchesPage").then((m) => ({ default: m.EmployeeMatchesPage })));
const ScenariosPage = lazy(() => import("@/features/analytics/ScenariosPage").then((m) => ({ default: m.ScenariosPage })));
const ScenarioComparePage = lazy(() => import("@/features/analytics/ScenarioComparePage").then((m) => ({ default: m.ScenarioComparePage })));
const ScenarioEditorPage = lazy(() => import("@/features/analytics/ScenarioEditorPage").then((m) => ({ default: m.ScenarioEditorPage })));

/** Shorthand for one guarded route. */
function guarded(permission: Permission | Permission[], path: string, element: ReactNode): RouteObject {
  return { element: <RequirePermission permission={permission} />, children: [{ path, element }] };
}

const ANALYTICS_READ: Permission[] = ["analytics:read:team", "analytics:read:all"];

function PageSuspense() {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full" />}>
      <Outlet />
    </Suspense>
  );
}

function RequireAuth() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading)
    return (
      <div className="grid min-h-dvh place-items-center" aria-busy="true" aria-label="Loading">
        <Skeleton className="h-2 w-40" />
      </div>
    );
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

/**
 * UX guard only — the API enforces the same permission (FR-PLAT-003).
 * A list means "any of"; nest two guards for "all of".
 */
export function RequirePermission({ permission }: { permission: Permission | Permission[] }) {
  const { can } = useAuth();
  const allowed = Array.isArray(permission) ? permission.some(can) : can(permission);
  return allowed ? <Outlet /> : <ForbiddenPage />;
}

/** Exported so tests can walk the route tree (app/routes.test.tsx). */
export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/activate", element: <ActivatePage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [{ element: <PageSuspense />, children: [
          { index: true, element: <OverviewPage /> },
          { element: <RequirePermission permission="directory:read" />, children: [{ path: "directory", element: <DirectoryPage /> }] },
          { element: <RequirePermission permission="audit:read" />, children: [{ path: "audit", element: <AuditPage /> }] },
          { element: <RequirePermission permission="system:metrics:read" />, children: [{ path: "system", element: <SystemPage /> }] },
          { path: "modules/:key", element: <ModulePage /> },
          {
            element: <RequirePermission permission="experience:use" />,
            children: [
              { path: "copilot", element: <CopilotPage /> },
              { path: "copilot/:conversationId", element: <CopilotPage /> },
              { path: "requests", element: <RequestsPage /> },
              { path: "requests/new", element: <NewRequestPage /> },
              { path: "requests/new/:key", element: <NewRequestPage /> },
              { path: "requests/:id", element: <RequestDetailPage /> },
              { path: "policies", element: <PoliciesPage /> },
              { path: "policies/:key", element: <PolicyPage /> },
              { path: "surveys", element: <SurveysPage /> },
              { path: "surveys/:id", element: <SurveyRespondPage /> },
              { path: "recognition", element: <RecognitionPage /> },
              { path: "growth", element: <GrowthPage /> },
            ],
          },
          { element: <RequirePermission permission="workflow:approve" />, children: [{ path: "approvals", element: <ApprovalsPage /> }] },
          { element: <RequirePermission permission="engagement:report" />, children: [{ path: "surveys/:id/results", element: <SurveyResultsPage /> }] },
          { element: <RequirePermission permission="talent:recommend" />, children: [{ path: "talent", element: <TalentPage /> }] },
          { element: <RequirePermission permission="workflow:admin" />, children: [{ path: "admin/request-types", element: <RequestTypesPage /> }] },
          // Module 1 — Core HR (MODULE1_PLAN.md section 6)
          guarded("employee:write", "people/new", <HirePage />),
          guarded("directory:read", "people/:id", <EmployeeFilePage />),
          guarded("directory:read", "org", <OrgPage />),
          guarded("org:read", "org/positions", <PositionsPage />),
          guarded("headcount:read", "org/headcount", <HeadcountPage />),
          guarded("time:record", "time", <MyTimePage />),
          guarded("time:approve", "time/team", <TeamTimePage />),
          guarded("directory:read", "leave", <MyLeavePage />),
          guarded("time:manage", "hr/absences", <AbsencesPage />),
          guarded("time:manage", "hr/leave-admin", <LeaveAdminPage />),
          guarded("payroll:read", "payroll", <RunsPage />),
          guarded("payroll:read", "payroll/runs/:id", <RunDetailPage />),
          guarded("payroll:report", "payroll/runs/:id/report", <StatutoryReportPage />),
          guarded("payroll:read", "payroll/benefits", <BenefitsPage />),
          guarded("payroll:manage", "hr/bank-changes", <BankChangesPage />),
          guarded("employee:write", "hr/profile-changes", <ProfileChangesPage />),
          guarded("ess:use", "me", <MyHrPage />),
          guarded("ess:use", "me/profile", <MyProfilePage />),
          guarded("ess:use", "me/documents", <MyDocumentsPage />),
          guarded("ess:use", "me/payslips", <MyPayslipsPage />),
          guarded("employee:read:team", "team", <MyTeamPage />),
          // Module 2 — Talent (MODULE2_PLAN.md section 6)
          guarded("recruit:read", "recruiting", <RecruitingPage />),
          guarded("recruit:requisition:create", "recruiting/requisitions/new", <NewRequisitionPage />),
          guarded("recruit:read", "recruiting/requisitions/:id", <RequisitionPage />),
          guarded("recruit:read", "recruiting/applications/:id", <ApplicationPage />),
          guarded("recruit:manage", "recruiting/candidates", <CandidatesPage />),
          guarded("recruit:interview", "recruiting/interviews", <InterviewsPage />),
          guarded("lifecycle:read", "lifecycle", <LifecyclePage />),
          guarded("lifecycle:task", "lifecycle/tasks", <LifecycleTasksPage />),
          guarded("lifecycle:read", "lifecycle/:id", <LifecycleCasePage />),
          guarded("lifecycle:manage", "admin/checklists", <ChecklistsAdminPage />),
          guarded("performance:use", "performance", <PerformancePage />),
          guarded("performance:review:team", "performance/team", <TeamReviewsPage />),
          guarded("performance:use", "performance/reviews/:cycleId", <ReviewCyclePage />),
          guarded("performance:use", "performance/feedback", <FeedbackPage />),
          guarded("performance:manage", "admin/review-cycles", <ReviewCyclesAdminPage />),
          guarded("learning:use", "learning", <LearningPage />),
          guarded("learning:use", "learning/me", <MyLearningPage />),
          guarded("learning:team", "learning/team", <TeamLearningPage />),
          guarded("learning:use", "learning/certifications", <CertificationsPage />),
          guarded("learning:manage", "admin/courses", <CoursesAdminPage />),
          guarded("career:use", "careers", <CareersPage />),
          guarded("career:use", "careers/openings", <OpeningsPage />),
          guarded("career:team", "careers/potential", <PotentialPage />),
          guarded("career:manage", "careers/succession", <SuccessionPage />),
          // Module 3 — People analytics (MODULE3_PLAN.md section 6.1)
          guarded(ANALYTICS_READ, "analytics", <IndicatorsPage />),
          guarded(ANALYTICS_READ, "analytics/indicators/:key", <IndicatorPage />),
          guarded("analytics:read:all", "analytics/forecast", <ForecastPage />),
          guarded("analytics:read:all", "analytics/attrition", <AttritionPage />),
          guarded("attrition:model:manage", "analytics/attrition/models", <AttritionModelsPage />),
          guarded("attrition:read", "analytics/attrition/:employeeId", <AttritionEmployeePage />),
          guarded(ANALYTICS_READ, "analytics/skills", <SkillsIntelligencePage />),
          guarded("talent:recommend", "analytics/skills/employees/:id", <EmployeeMatchesPage />),
          {
            // Scenarios need both permissions: two nested guards.
            element: <RequirePermission permission="analytics:read:all" />,
            children: [
              guarded("analytics:cost:read", "analytics/scenarios", <ScenariosPage />),
              guarded("analytics:cost:read", "analytics/scenarios/compare", <ScenarioComparePage />),
              guarded("analytics:cost:read", "analytics/scenarios/new", <ScenarioEditorPage />),
              guarded("analytics:cost:read", "analytics/scenarios/:id", <ScenarioEditorPage />),
            ],
          },
          { path: "*", element: <NotFoundPage /> },
        ] }],
      },
    ],
  },
];

export const router = createBrowserRouter(routes);
