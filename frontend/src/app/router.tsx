import { lazy, Suspense } from "react";
import { Navigate, Outlet, createBrowserRouter, useLocation } from "react-router";
import { useAuth, type Permission } from "./auth";
import { AppShell } from "@/layouts/AppShell";
import { LoginPage } from "@/features/auth/LoginPage";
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

/** UX guard only — the API enforces the same permission (FR-PLAT-003). */
function RequirePermission({ permission }: { permission: Permission }) {
  const { can } = useAuth();
  return can(permission) ? <Outlet /> : <ForbiddenPage />;
}

export const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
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
          { path: "*", element: <NotFoundPage /> },
        ] }],
      },
    ],
  },
]);
