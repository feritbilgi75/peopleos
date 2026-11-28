import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import { Route } from "react-router";
import { NOT_FOUND_LABEL, locate } from "@/app/breadcrumbs";
import { renderApp } from "@/test/render";
import { ROLE_PERMISSIONS, permissionsOf, type RoleName } from "@/test/roles";
import { ACCESS, accessFor } from "./access";
import { OverviewPage } from "./OverviewPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(role: RoleName) {
  renderApp(<Route path="/" element={<OverviewPage />} />, {
    permissions: permissionsOf(role),
    handler: (url) => {
      if (url.pathname === "/api/v1/modules") return { scope_notice: "Demo data only.", platform: [], modules: [] };
      if (url.pathname === "/api/v1/experience/summary") return { awaiting_my_decision: 0, open_requests: 0, surveys_to_answer: 0 };
      if (url.pathname.startsWith("/api/v1/directory/employees/")) return [];
      return null;
    },
  });
}

const doPanel = async () => within(await screen.findByRole("region", { name: "What you can do" }));

describe("overview: what you can do", () => {
  it("has a sentence for every permission any demo role holds", () => {
    const described = new Set(ACCESS.flatMap((a) => a.items.map((i) => i.permission)));
    const held = new Set(Object.values(ROLE_PERMISSIONS).flat());
    expect([...held].filter((p) => !described.has(p))).toEqual([]);
  });

  it("links each sentence only to a page that exists", () => {
    const dead = ACCESS.flatMap((a) => a.items).filter((i) => i.to && locate(i.to.split("?")[0]!).label === NOT_FOUND_LABEL);
    expect(dead).toEqual([]);
  });

  it("shows an employee their own work and nothing about hiring, payroll or analytics", async () => {
    open("employee");
    const panel = await doPanel();
    expect(panel.getByText("Record your hours and ask for flexible work")).toBeInTheDocument();
    expect(panel.getByText("Browse and join courses, and keep track of your certifications")).toBeInTheDocument();
    for (const hidden of [/pay runs/, /job requisition/, /company-wide/, /Hire people/, /attrition/, /succession plans/]) {
      expect(panel.queryByText(hidden)).toBeNull();
    }
  });

  it("shows HR the Core HR, Talent and analytics duties as links to their pages", async () => {
    open("hr_admin");
    const panel = await doPanel();
    expect(panel.getByRole("link", { name: /Hire people and edit employee files/ })).toHaveAttribute("href", "/people/new");
    expect(panel.getByRole("link", { name: /Read pay runs/ })).toHaveAttribute("href", "/payroll");
    expect(panel.getByRole("link", { name: /Maintain succession plans/ })).toHaveAttribute("href", "/careers/succession");
    expect(panel.getByRole("link", { name: /Train and activate attrition models/ })).toHaveAttribute("href", "/analytics/attrition/models");
    for (const area of ["Core HR", "Talent", "People analytics", "HR services"]) expect(panel.getByRole("region", { name: area })).toBeInTheDocument();
  });

  it("drops an area when the role holds nothing in it", () => {
    expect(accessFor(["audit:read"]).map((a) => a.label)).toEqual(["Administration"]);
    expect(accessFor([])).toEqual([]);
  });

  it("says so when the role has no data permissions", async () => {
    renderApp(<Route path="/" element={<OverviewPage />} />, { permissions: [], handler: () => ({ scope_notice: "", platform: [], modules: [] }) });
    expect(await screen.findByText("Your role has no data permissions.")).toBeInTheDocument();
  });
});
