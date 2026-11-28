import { describe, expect, it } from "vitest";
import type { Permission } from "./auth";
import { visibleNav } from "./navigation";
import { permissionsOf, type RoleName } from "@/test/roles";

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

const MODULES = ["Core HR", "Talent", "People analytics", "AI & automation"];
const TALENT_SELF = ["Interviews", "Joiners and leavers", "My tasks", "Goals and reviews", "Feedback", "Learning", "Careers"];
const SERVICES_SELF = ["Ask HR", "My requests", "Policies", "Surveys", "Recognition", "My skills"];
const HR_TALENT = ["Hiring", ...TALENT_SELF];
const HR_ANALYTICS = ["Indicators", "Forecast", "Attrition", "Skills", "Scenarios"];

/** Role by menu: what each demo role is shown, group by group and in order. */
const MENU_BY_ROLE: Record<RoleName, Record<string, string[]>> = {
  employee: {
    Workspace: ["Overview", "People directory"],
    "Core HR": ["My HR", "My time", "Leave", "Org chart"],
    Talent: TALENT_SELF,
    "HR services": SERVICES_SELF,
    "HRM modules": MODULES,
  },
  manager: {
    Workspace: ["Overview", "People directory"],
    "Core HR": ["My HR", "My time", "Team time", "Leave", "Team", "Org chart"],
    Talent: HR_TALENT,
    "People analytics": ["Indicators", "Skills"],
    "HR services": ["Ask HR", "My requests", "Approvals", "Policies", "Surveys", "Recognition", "My skills", "Talent decisions"],
    "HRM modules": MODULES,
  },
  hr_specialist: {
    Workspace: ["Overview", "People directory"],
    "Core HR": ["My HR", "My time", "Team time", "Leave", "Org chart", "Payroll"],
    Talent: HR_TALENT,
    "People analytics": HR_ANALYTICS,
    "HR services": ["Ask HR", "My requests", "Approvals", "Policies", "Surveys", "Recognition", "My skills", "Talent decisions"],
    "HRM modules": MODULES,
    Administration: ["Checklists", "Review cycles", "Courses", "Absences", "Leave admin"],
  },
  hr_admin: {
    Workspace: ["Overview", "People directory"],
    "Core HR": ["My HR", "My time", "Team time", "Leave", "Org chart", "Payroll"],
    Talent: HR_TALENT,
    "People analytics": HR_ANALYTICS,
    "HR services": ["Ask HR", "My requests", "Approvals", "Policies", "Surveys", "Recognition", "My skills", "Talent decisions"],
    "HRM modules": MODULES,
    Administration: ["Request types", "Checklists", "Review cycles", "Courses", "Absences", "Leave admin"],
  },
  system_admin: { Workspace: ["Overview"], "HRM modules": MODULES, Administration: ["System health"] },
  auditor: { Workspace: ["Overview"], "HRM modules": MODULES, Administration: ["Audit log"] },
};

describe("menu by role (every demo role, every group)", () => {
  it.each(Object.keys(MENU_BY_ROLE) as RoleName[])("%s", (role) => {
    expect(labels(permissionsOf(role))).toEqual(MENU_BY_ROLE[role]);
  });

  it("lists the groups in a fixed order: own work, then the organisation, then the guide and administration", () => {
    const order = Object.keys(labels(permissionsOf("hr_admin")));
    expect(order).toEqual(["Workspace", "Core HR", "Talent", "People analytics", "HR services", "HRM modules", "Administration"]);
  });

  it("keeps the employee menu short: no pay, no hiring, no analytics, no administration", () => {
    const names = Object.values(labels(permissionsOf("employee"))).flat();
    for (const hidden of ["Payroll", "Hiring", "Indicators", "Team time", "Absences", "Leave admin", "Approvals", "Checklists"]) {
      expect(names).not.toContain(hidden);
    }
  });

  it("gives every page that needs two permissions to people who hold both only", () => {
    expect(labels(["analytics:cost:read"])["People analytics"]).toBeUndefined();
    expect(labels(["analytics:read:all"])["People analytics"]).toEqual(["Indicators", "Forecast", "Attrition", "Skills"]);
    expect(labels(["analytics:read:all", "analytics:cost:read"])["People analytics"]).toContain("Scenarios");
  });
});
