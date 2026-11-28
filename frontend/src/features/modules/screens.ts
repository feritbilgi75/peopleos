import type { Permission } from "@/app/auth";
import { NAV, canOpen } from "@/app/navigation";

/**
 * The screens that carry each catalogue feature, by feature key. Only menu pages are listed,
 * so a link here is a page the menu already offers, with the menu's own permission rule.
 */
const SCREENS: Record<string, string[]> = {
  // Module 1
  hris: ["/directory"],
  org: ["/org"],
  time: ["/time", "/time/team", "/leave"],
  payroll: ["/payroll"],
  ess: ["/me"],
  // Module 2
  ats: ["/recruiting", "/recruiting/interviews"],
  onboarding: ["/lifecycle", "/lifecycle/tasks"],
  performance: ["/performance", "/performance/feedback"],
  learning: ["/learning"],
  succession: ["/careers"],
  // Module 3
  dashboard: ["/analytics"],
  planning: ["/analytics/forecast"],
  attrition: ["/analytics/attrition"],
  skills: ["/analytics/skills"],
  scenarios: ["/analytics/scenarios"],
  // Module 4
  copilot: ["/copilot"],
  workflows: ["/requests", "/approvals", "/admin/request-types"],
  "decision-support": ["/talent", "/growth"],
  engagement: ["/surveys", "/recognition"],
};

export interface Screen { to: string; label: string }

/** The screens of a feature that this person's role can open. */
export function screensFor(featureKey: string, can: (p: Permission) => boolean): Screen[] {
  const items = NAV.flatMap((g) => g.items);
  return (SCREENS[featureKey] ?? []).flatMap((to) => {
    const item = items.find((i) => i.to === to);
    return item && canOpen(item, can) ? [{ to, label: item.label }] : [];
  });
}
