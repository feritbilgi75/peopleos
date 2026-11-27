import { describe, expect, it } from "vitest";
import type { Permission } from "./auth";
import { visibleNav } from "./navigation";

function labels(perms: Permission[]): Record<string, string[]> {
  const can = (p: Permission) => perms.includes(p);
  return Object.fromEntries(visibleNav(can).map((g) => [g.label, g.items.map((i) => i.label)]));
}

const EMPLOYEE: Permission[] = [
  "directory:read", "experience:use", "time:record", "ess:use", "recruit:interview", "lifecycle:read",
  "lifecycle:task", "performance:use", "learning:use", "career:use",
];
const MANAGER: Permission[] = [...EMPLOYEE, "employee:read:team", "analytics:read:team", "recruit:read"];
const HR_SPECIALIST: Permission[] = [...EMPLOYEE, "payroll:read", "analytics:read:all", "analytics:cost:read"];

describe("Module 1–3 navigation", () => {
  it("shows an employee only their own Core HR and Talent entries", () => {
    const nav = labels(EMPLOYEE);
    expect(nav["Core HR"]).toEqual(["My HR", "My time", "Leave", "Org chart"]);
    expect(nav["Talent"]).toEqual(["Interviews", "Joiners and leavers", "My tasks", "Goals and reviews", "Feedback", "Learning", "Careers"]);
    expect(nav["People analytics"]).toBeUndefined();
  });

  it("shows a manager team analytics through the any-of rule", () => {
    const nav = labels(MANAGER);
    expect(nav["Core HR"]).toContain("Team");
    expect(nav["Talent"]).toContain("Hiring");
    expect(nav["People analytics"]).toEqual(["Indicators", "Skills"]);
  });

  it("shows HR the company-wide analytics and payroll", () => {
    const nav = labels(HR_SPECIALIST);
    expect(nav["Core HR"]).toContain("Payroll");
    expect(nav["People analytics"]).toEqual(["Indicators", "Forecast", "Attrition", "Skills", "Scenarios"]);
  });

  it("shows operators none of the new groups", () => {
    const nav = labels(["system:metrics:read"]);
    expect(Object.keys(nav)).toEqual(["Workspace", "HRM modules", "Administration"]);
  });
});
