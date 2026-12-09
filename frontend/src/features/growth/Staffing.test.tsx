import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { GrowthPage } from "@/features/growth/GrowthPage";
import { renderApp, type Handler } from "@/test/render";
import type { AllocationOption, OpenRequisition, Shortlist } from "./staffingApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const requisition: OpenRequisition = { id: 12, title: "Backend engineer", department_name: "Engineering", headcount: 1, skills: ["Python"] };
const shortlist: Shortlist = {
  requisition_id: 12,
  title: "Backend engineer",
  department_name: "Engineering",
  headcount: 1,
  reasons: ["A suggestion only: nobody is rejected, moved to another stage or hired by it."],
  ranked: [
    { rank: 1, application_id: 41, label: "Application #41", stage: "screening", score: 75, rules_version: "kw-1", matched: ["Python"], unmatched: [], missing_required: [], reasons: ["CV screening score 75 of 100 (Module 2 rules kw-1)."] },
    { rank: 2, application_id: 44, label: "Application #44", stage: "applied", score: null, rules_version: null, matched: [], unmatched: ["Python"], missing_required: [], reasons: ["Not screened yet: run the CV screening in Recruiting first. Listed last until then."] },
  ],
};
const option: AllocationOption = {
  department_id: 3, department_name: "Support", skill_key: "sql", skill_name: "SQL", target_level: 3, people_short: 2, gap_pp: 40, critical: true, mode: "permanent",
  donors: [{ department_id: 1, department_name: "Engineering", holders: 6, spare: 3 }], roles: [],
  reasons: ["Support is 2 people short of its Module 3 target for SQL at level 3 (40 percentage points below target)."],
  min_group_size: 5, hidden_departments: 1,
};

const handler: Handler = (url) => {
  if (url.pathname === "/api/v1/decision/requisitions") return [requisition];
  if (url.pathname === "/api/v1/decision/requisitions/12/shortlist") return shortlist;
  if (url.pathname === "/api/v1/decision/allocation") return [option];
  if (url.pathname === "/api/v1/decision/staffing-recommendations") return [];
  if (url.pathname === "/api/v1/decision/me/skills" || url.pathname === "/api/v1/decision/roles") return [];
  return null;
};

function open(permissions: string[]) {
  return renderApp(<Route path="/growth" element={<GrowthPage />} />, { at: "/growth", permissions, handler });
}

describe("growth page: hiring and allocation suggestions (FR-DECISION-007/008)", () => {
  it("hides the staffing views from people without talent:recommend", async () => {
    open(["experience:use"]);
    expect(await screen.findByRole("heading", { name: "My skills" })).toBeInTheDocument();
    expect(screen.queryByRole("tablist", { name: "Growth view" })).not.toBeInTheDocument();
  });

  it("ranks applications without names, says a person decides and proposes for review", async () => {
    open(["experience:use", "talent:recommend", "employee:read:all"]);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("tab", { name: "Hiring shortlist" }));
    await user.selectOptions(await screen.findByLabelText("Open requisition"), "12");
    const list = await screen.findByRole("list", { name: "Ranked applications" });
    expect(within(list).getByText("Application #41")).toBeInTheDocument();
    expect(within(list).getByText("Not screened yet")).toBeInTheDocument();
    expect(screen.getAllByText(/the decision is a person's/).length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: "Propose for review" }));
    const fetchMock = globalThis.fetch as unknown as { mock: { calls: [unknown, RequestInit?][] } };
    const post = fetchMock.mock.calls.find((c) => c[1]?.method === "POST");
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ kind: "recruitment", requisition_id: 12 });
  });

  it("shows allocation by team and skill, with the move type in text and no pay", async () => {
    open(["experience:use", "talent:recommend", "employee:read:all"]);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("tab", { name: "Team allocation" }));
    const list = await screen.findByRole("list", { name: "Allocation suggestions" });
    expect(within(list).getByText("Support: SQL at level 3")).toBeInTheDocument();
    expect(within(list).getByText("Permanent move")).toBeInTheDocument();
    expect(within(list).getByText(/Spare in Engineering \(3\)/)).toBeInTheDocument();
    expect(screen.getByText(/1 hidden/)).toBeInTheDocument();
    expect(document.body.textContent ?? "").not.toMatch(/salary|wage|€|\$/i);
  });

  it("offers team allocation only with company-wide read access", async () => {
    open(["experience:use", "talent:recommend"]);
    expect(await screen.findByRole("tab", { name: "Hiring shortlist" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Team allocation" })).not.toBeInTheDocument();
  });
});
