import {
  Activity, BarChart3, Briefcase, Building2, ClipboardCheck, Contact, FileText, Home, Inbox, MessageCircleQuestion,
  ScrollText, Settings2, Sparkles, Star, Target, TrendingUp, Vote, type LucideIcon,
} from "lucide-react";
import type { Permission } from "./auth";
import type { ScopeStatus } from "@/services/api";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Shown only when the user's role grants this permission. The backend re-checks. */
  permission?: Permission;
  scope?: ScopeStatus;
  keywords?: string;
}
export interface NavGroup { label: string; items: NavItem[] }

export const NAV: NavGroup[] = [
  {
    label: "Workspace",
    items: [
      { to: "/", label: "Overview", icon: Home, keywords: "home dashboard start" },
      { to: "/directory", label: "People directory", icon: Contact, permission: "directory:read", keywords: "employees search team colleagues" },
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
      { to: "/modules/core-hr", label: "Core HR", icon: Building2, scope: "architecture_only", keywords: "hris payroll leave organisation" },
      { to: "/modules/talent", label: "Talent", icon: Briefcase, scope: "architecture_only", keywords: "recruitment onboarding performance learning" },
      { to: "/modules/analytics", label: "People analytics", icon: BarChart3, scope: "architecture_only", keywords: "dashboard forecasting attrition" },
      { to: "/modules/experience", label: "AI & automation", icon: Sparkles, scope: "implemented", keywords: "module 4 scope" },
    ],
  },
  {
    label: "Administration",
    items: [
      { to: "/admin/request-types", label: "Request types", icon: Settings2, permission: "workflow:admin", keywords: "workflow builder definitions steps form" },
      { to: "/audit", label: "Audit log", icon: ScrollText, permission: "audit:read", keywords: "security events integrity" },
      { to: "/system", label: "System health", icon: Activity, permission: "system:metrics:read", keywords: "metrics readiness latency" },
    ],
  },
];

export function visibleNav(can: (p: Permission) => boolean): NavGroup[] {
  return NAV.map((g) => ({ ...g, items: g.items.filter((i) => !i.permission || can(i.permission)) })).filter(
    (g) => g.items.length > 0,
  );
}

export function findNav(pathname: string): NavItem | undefined {
  const all = NAV.flatMap((g) => g.items);
  return all.filter((i) => (i.to === "/" ? pathname === "/" : pathname.startsWith(i.to))).sort((a, b) => b.to.length - a.to.length)[0];
}
