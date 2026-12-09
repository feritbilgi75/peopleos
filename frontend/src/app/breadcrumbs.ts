import { matchPath } from "react-router";
import { NAV, findNav } from "./navigation";

export interface Crumb {
  label: string;
  /** Present on the parent crumb only; the current page is plain text. */
  to?: string;
}

interface Page {
  /** A react-router path, as written in router.tsx (with a leading slash). */
  path: string;
  label: string;
  /** The menu entry this page belongs under. */
  parent: string;
}

/**
 * Names for every route that has no menu entry of its own. Order matters: a fixed path such
 * as /people/new must come before /people/:id, which would also match it.
 * app/routes.test.tsx fails when a route is in neither this list nor the menu.
 */
export const PAGES: Page[] = [
  { path: "/copilot/:conversationId", label: "Conversation", parent: "/copilot" },
  { path: "/requests/new", label: "New request", parent: "/requests" },
  { path: "/requests/new/:key", label: "New request", parent: "/requests" },
  { path: "/requests/:id", label: "Request", parent: "/requests" },
  { path: "/policies/:key", label: "Policy", parent: "/policies" },
  { path: "/surveys/:id/results", label: "Survey results", parent: "/surveys" },
  { path: "/surveys/:id", label: "Survey", parent: "/surveys" },
  // Module 1
  { path: "/people/new", label: "Hire someone", parent: "/directory" },
  { path: "/people/:id", label: "Employee file", parent: "/directory" },
  { path: "/org/positions", label: "Positions", parent: "/org" },
  { path: "/org/headcount", label: "Headcount", parent: "/org" },
  { path: "/payroll/runs/:id/report", label: "Statutory report", parent: "/payroll" },
  { path: "/payroll/runs/:id", label: "Pay run", parent: "/payroll" },
  { path: "/payroll/benefits", label: "Benefit plans", parent: "/payroll" },
  { path: "/hr/bank-changes", label: "Bank changes", parent: "/payroll" },
  { path: "/hr/profile-changes", label: "Name and email changes", parent: "/directory" },
  { path: "/me/profile", label: "My profile", parent: "/me" },
  { path: "/me/documents", label: "My documents", parent: "/me" },
  { path: "/me/payslips", label: "My payslips", parent: "/me" },
  // Module 2
  { path: "/recruiting/requisitions/new", label: "New requisition", parent: "/recruiting" },
  { path: "/recruiting/requisitions/:id", label: "Requisition", parent: "/recruiting" },
  { path: "/recruiting/applications/:id", label: "Application", parent: "/recruiting" },
  { path: "/recruiting/candidates", label: "Candidates", parent: "/recruiting" },
  { path: "/lifecycle/:id", label: "Case", parent: "/lifecycle" },
  { path: "/performance/team", label: "Team reviews", parent: "/performance" },
  { path: "/performance/reviews/:cycleId", label: "Review", parent: "/performance" },
  { path: "/learning/me", label: "My learning", parent: "/learning" },
  { path: "/learning/team", label: "Team learning", parent: "/learning" },
  { path: "/learning/certifications", label: "Certifications", parent: "/learning" },
  { path: "/careers/openings", label: "Internal openings", parent: "/careers" },
  { path: "/careers/potential", label: "High potential", parent: "/careers" },
  { path: "/careers/succession", label: "Succession", parent: "/careers" },
  // Module 3
  { path: "/analytics/indicators/:key", label: "Indicator", parent: "/analytics" },
  { path: "/analytics/attrition/models", label: "Models", parent: "/analytics/attrition" },
  { path: "/analytics/attrition/:employeeId", label: "Employee risk", parent: "/analytics/attrition" },
  { path: "/analytics/skills/employees/:id", label: "Role matches", parent: "/analytics/skills" },
  { path: "/analytics/scenarios/compare", label: "Compare", parent: "/analytics/scenarios" },
  { path: "/analytics/scenarios/new", label: "New scenario", parent: "/analytics/scenarios" },
  { path: "/analytics/scenarios/:id", label: "Scenario", parent: "/analytics/scenarios" },
];

export const NOT_FOUND_LABEL = "Page not found";

/** The page's name and the menu entry it lives under, for the breadcrumb and the open menu group. */
export function locate(pathname: string): { label: string; parent?: string; nav?: string } {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  const entry = findNav(path);
  if (entry) return { label: entry.label, nav: entry.to };
  const page = PAGES.find((p) => matchPath({ path: p.path, end: true }, path));
  if (page) return { label: page.label, parent: page.parent, nav: page.parent };
  return { label: NOT_FOUND_LABEL };
}

/** What the breadcrumb shows after the company name. */
export function breadcrumbs(pathname: string): Crumb[] {
  const here = locate(pathname);
  const parent = here.parent ? findNav(here.parent) : undefined;
  return parent ? [{ label: parent.label, to: parent.to }, { label: here.label }] : [{ label: here.label }];
}

/** The menu group that holds the page, so it can stay open. */
export function groupOf(pathname: string): string | undefined {
  const to = locate(pathname).nav;
  return NAV.find((g) => g.items.some((i) => i.to === to))?.label;
}
