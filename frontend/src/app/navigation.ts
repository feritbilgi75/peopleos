import {
  Activity, BarChart3, BookOpen, Briefcase, Building2, CalendarClock, CalendarDays, ChartLine, ClipboardCheck, Clock, Contact,
  DoorOpen, FileText, FlaskConical, Gauge, Goal, GraduationCap, Home, Inbox, ListChecks, ListTodo, MessageCircleQuestion,
  MessageSquareText, MessagesSquare, Network, Puzzle, ScrollText, Settings2, Signpost, Sparkles, Star, Target,
  TrendingDown, TrendingUp, UserPlus, UserRound, UserRoundX, Users, Vote, Wallet, type LucideIcon,
} from "lucide-react";
import type { Permission } from "./auth";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Shown only when the user's role grants this permission (a list means any of). The backend re-checks. */
  permission?: Permission | Permission[];
  /** A second permission that is also required (the route is guarded twice). */
  and?: Permission;
  keywords?: string;
}
export interface NavGroup {
  label: string;
  items: NavItem[];
  /** The first group has no heading and cannot be folded: it holds the way home. */
  fixed?: boolean;
}

/**
 * The menu. Groups run from the person's own work to the organisation's, then the module
 * guide and administration. Every route that is not listed here is reached from a page that
 * is (app/routes.test.tsx proves it), and `breadcrumbs.ts` names it.
 */
export const NAV: NavGroup[] = [
  {
    label: "Workspace",
    fixed: true,
    items: [
      { to: "/", label: "Overview", icon: Home, keywords: "home dashboard start" },
      { to: "/directory", label: "People directory", icon: Contact, permission: "directory:read", keywords: "employees search team colleagues hire" },
    ],
  },
  {
    label: "Core HR",
    items: [
      { to: "/me", label: "My HR", icon: UserRound, permission: "ess:use", keywords: "self service contract payslip documents profile" },
      { to: "/time", label: "My time", icon: Clock, permission: "time:record", keywords: "attendance timesheet hours overtime flexible" },
      { to: "/time/team", label: "Team time", icon: CalendarClock, permission: "time:approve", keywords: "timesheets approve flexible work requests week" },
      { to: "/leave", label: "Leave", icon: CalendarDays, permission: "directory:read", keywords: "holiday vacation balance absence" },
      { to: "/team", label: "Team", icon: Users, permission: "employee:read:team", keywords: "reports manager direct" },
      { to: "/org", label: "Org chart", icon: Network, permission: "directory:read", keywords: "organisation departments positions headcount" },
      { to: "/payroll", label: "Payroll", icon: Wallet, permission: "payroll:read", keywords: "pay runs payslips benefits salary bank" },
    ],
  },
  {
    label: "Talent",
    items: [
      { to: "/recruiting", label: "Hiring", icon: UserPlus, permission: "recruit:read", keywords: "recruitment requisitions candidates applicants" },
      { to: "/recruiting/interviews", label: "Interviews", icon: MessagesSquare, permission: "recruit:interview", keywords: "panel feedback candidates" },
      { to: "/lifecycle", label: "Joiners and leavers", icon: DoorOpen, permission: "lifecycle:read", keywords: "onboarding offboarding checklist" },
      { to: "/lifecycle/tasks", label: "My tasks", icon: ListTodo, permission: "lifecycle:task", keywords: "onboarding offboarding to do" },
      { to: "/performance", label: "Goals and reviews", icon: Goal, permission: "performance:use", keywords: "performance objectives appraisal team reviews" },
      { to: "/performance/feedback", label: "Feedback", icon: MessageSquareText, permission: "performance:use", keywords: "360 peer review" },
      { to: "/learning", label: "Learning", icon: GraduationCap, permission: "learning:use", keywords: "training courses certifications development" },
      { to: "/careers", label: "Careers", icon: Signpost, permission: "career:use", keywords: "career path succession internal openings potential" },
    ],
  },
  {
    label: "People analytics",
    items: [
      { to: "/analytics", label: "Indicators", icon: Gauge, permission: ["analytics:read:team", "analytics:read:all"], keywords: "dashboard headcount turnover absence metrics" },
      { to: "/analytics/forecast", label: "Forecast", icon: ChartLine, permission: "analytics:read:all", keywords: "workforce planning projection" },
      { to: "/analytics/attrition", label: "Attrition", icon: TrendingDown, permission: "analytics:read:all", keywords: "retention risk leavers" },
      { to: "/analytics/skills", label: "Skills", icon: Puzzle, permission: ["analytics:read:team", "analytics:read:all"], keywords: "skills gaps supply intelligence" },
      { to: "/analytics/scenarios", label: "Scenarios", icon: FlaskConical, permission: "analytics:cost:read", and: "analytics:read:all", keywords: "what if simulation decision" },
    ],
  },
  {
    label: "HR services",
    items: [
      { to: "/copilot", label: "Ask HR", icon: MessageCircleQuestion, permission: "experience:use", keywords: "copilot assistant question chat ai help" },
      { to: "/requests", label: "My requests", icon: FileText, permission: "experience:use", keywords: "leave vacation document onboarding workflow submit" },
      { to: "/approvals", label: "Approvals", icon: Inbox, permission: "workflow:approve", keywords: "inbox approve reject tasks" },
      { to: "/policies", label: "Policies", icon: ClipboardCheck, permission: "experience:use", keywords: "handbook knowledge base rules" },
      { to: "/surveys", label: "Surveys", icon: Vote, permission: "experience:use", keywords: "engagement pulse feedback anonymous" },
      { to: "/recognition", label: "Recognition", icon: Star, permission: "experience:use", keywords: "kudos thanks values" },
      { to: "/growth", label: "My skills", icon: TrendingUp, permission: "experience:use", keywords: "career development training courses gap" },
      { to: "/talent", label: "Talent decisions", icon: Target, permission: "talent:recommend", keywords: "skills match recommendation succession" },
    ],
  },
  {
    label: "HRM modules",
    items: [
      { to: "/modules/core-hr", label: "Core HR", icon: Building2, keywords: "module 1 hris payroll leave organisation scope" },
      { to: "/modules/talent", label: "Talent", icon: Briefcase, keywords: "module 2 recruitment onboarding performance learning scope" },
      { to: "/modules/analytics", label: "People analytics", icon: BarChart3, keywords: "module 3 dashboard forecasting attrition scope" },
      { to: "/modules/experience", label: "AI & automation", icon: Sparkles, keywords: "module 4 scope" },
    ],
  },
  {
    label: "Administration",
    items: [
      { to: "/admin/request-types", label: "Request types", icon: Settings2, permission: "workflow:admin", keywords: "workflow builder definitions steps form" },
      { to: "/admin/checklists", label: "Checklists", icon: ListChecks, permission: "lifecycle:manage", keywords: "onboarding offboarding templates" },
      { to: "/admin/review-cycles", label: "Review cycles", icon: Goal, permission: "performance:manage", keywords: "performance appraisal release" },
      { to: "/admin/courses", label: "Courses", icon: BookOpen, permission: "learning:manage", keywords: "catalogue training programs" },
      { to: "/hr/absences", label: "Absences", icon: UserRoundX, permission: "time:manage", keywords: "sickness record absence employee" },
      { to: "/hr/leave-admin", label: "Leave admin", icon: CalendarDays, permission: "time:manage", keywords: "leave entitlement adjustment balances" },
      { to: "/audit", label: "Audit log", icon: ScrollText, permission: "audit:read", keywords: "security events integrity" },
      { to: "/system", label: "System health", icon: Activity, permission: "system:metrics:read", keywords: "metrics readiness latency" },
    ],
  },
];

/** Whether the role may open this menu page (the same rule the route guard applies). */
export function canOpen(item: NavItem, can: (p: Permission) => boolean): boolean {
  if (item.and && !can(item.and)) return false;
  if (!item.permission) return true;
  return Array.isArray(item.permission) ? item.permission.some(can) : can(item.permission);
}

export function visibleNav(can: (p: Permission) => boolean): NavGroup[] {
  return NAV.map((g) => ({ ...g, items: g.items.filter((i) => canOpen(i, can)) })).filter(
    (g) => g.items.length > 0,
  );
}

export function findNav(pathname: string): NavItem | undefined {
  return NAV.flatMap((g) => g.items).find((i) => i.to === pathname);
}
