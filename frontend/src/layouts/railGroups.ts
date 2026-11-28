import type { NavGroup } from "@/app/navigation";

/**
 * Folding the menu. A person who can open more than this many pages (an employee has about
 * twenty) starts with every group folded except the one they are in; a person with a short
 * menu (an auditor, an operator) sees everything. A choice they make is remembered.
 */
export const SHORT_MENU = 14;

export const GROUPS_KEY = "peopleos.rail.groups";
export type Saved = Record<string, boolean>;

export function isOpen(group: NavGroup, groups: NavGroup[], saved: Saved): boolean {
  if (group.fixed) return true;
  const total = groups.reduce((n, g) => n + g.items.length, 0);
  return saved[group.label] ?? total <= SHORT_MENU;
}

export function loadSaved(): Saved {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(GROUPS_KEY) ?? "{}");
    return raw && typeof raw === "object" && !Array.isArray(raw)
      ? Object.fromEntries(Object.entries(raw).filter(([, v]) => typeof v === "boolean"))
      : {};
  } catch {
    return {};
  }
}
