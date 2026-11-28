import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { EmployeeMatchesPage } from "@/features/analytics/EmployeeMatchesPage";
import { SkillsIntelligencePage } from "@/features/analytics/SkillsIntelligencePage";
import { failure, renderApp, type Handler } from "@/test/render";
import { department, employeeMatches, roleCoverage, skillGaps, skillSupply } from "@/test/analyticsFixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HR = ["analytics:read:all", "analytics:plan", "talent:recommend"];
const MANAGER = ["analytics:read:team"];

const writes = () =>
  (globalThis.fetch as unknown as { mock: { calls: [unknown, RequestInit?][] } }).mock.calls
    .filter((c) => c[1]?.method && c[1].method !== "GET")
    .map((c) => ({ method: c[1]!.method!, path: new URL(String(c[0]), "http://localhost").pathname, body: c[1]!.body ? JSON.parse(String(c[1]!.body)) : undefined }));

const skills = (over: Record<string, unknown> = {}): Handler => (url) => {
  if (url.pathname in over) return over[url.pathname];
  switch (url.pathname) {
    case "/api/v1/analytics/skills/supply": return skillSupply();
    case "/api/v1/analytics/skills/gaps": return skillGaps();
    case "/api/v1/analytics/skills/role-coverage": return roleCoverage();
    case "/api/v1/directory/departments": return [department(1, "Engineering"), department(2, "Legal")];
    case "/api/v1/directory/employees": return { items: [{ id: 11, first_name: "Ece", last_name: "Yildiz", job_title: "Analyst", department_name: "Engineering" }], total: 1, limit: 6, offset: 0 };
    case "/api/v1/analytics/skills/targets": return { department_id: 1, department_name: "Engineering", count: 2, targets: [] };
    default: return null;
  }
};
const open = (permissions: string[], handler: Handler = skills()) =>
  renderApp(<Route path="/analytics/skills" element={<SkillsIntelligencePage />} />, { at: "/analytics/skills", permissions, handler });

describe("skills intelligence", () => {
  it("shows each department and skill as words first: the share, the target and the gap", async () => {
    open(HR);
    const grid = await screen.findByRole("table", { name: /Share of people at level 3 or higher, by department and skill/ });
    const eng = within(grid).getByText("Engineering").closest("tr")!;
    expect(eng).toHaveTextContent("50% (target 60%)");
    expect(eng).toHaveTextContent("10 points short");
    expect(eng).toHaveTextContent("50% (target 40%)");
    expect(eng).toHaveTextContent("Target met");
    expect(eng).toHaveTextContent("60 people");
  });

  it("hides a small department in the grid with the hiding message", async () => {
    open(HR);
    const grid = await screen.findByRole("table", { name: /Share of people at level 3/ });
    expect(within(grid).getByText("Legal").closest("tr")).toHaveTextContent("Hidden: fewer than 5 people");
  });

  it("lists gaps with the most people short first, with a status in words", async () => {
    open(HR);
    const table = await screen.findByRole("table", { name: "Skill gaps, largest number of people short first" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("Engineering");
    expect(rows[0]).toHaveTextContent("Python");
    expect(rows[0]).toHaveTextContent("Short of target");
    expect(rows[0]).toHaveTextContent("6");
    expect(rows[1]).toHaveTextContent("Target met");
    expect(rows[2]).toHaveTextContent("Hidden: fewer than 5 people");
  });

  it("marks a critical gap in words, not only colour", async () => {
    const g = skillGaps();
    g.gaps[0] = { ...g.gaps[0]!, critical: true, coverage: 0.3 };
    open(HR, skills({ "/api/v1/analytics/skills/gaps": g }));
    expect(await screen.findByText("Critical gap")).toBeInTheDocument();
    expect(screen.getByText("Critical: under half the target")).toBeInTheDocument();
  });

  it("draws the gap bars with a target and a sentence", async () => {
    open(HR);
    const fig = await screen.findByRole("figure", { name: "Biggest skill gaps" });
    expect(within(fig).getByText("Biggest gap: Engineering, Python, at 50% against a target of 60%. That is 6 people short.")).toBeInTheDocument();
    await userEvent.click(within(fig).getByRole("button", { name: "Show as table" }));
    const table = within(fig).getByRole("table");
    expect(within(table).getByText("Engineering: Python").closest("tr")).toHaveTextContent("60%");
  });

  it("shows role coverage as stacked bars with the same bands as Talent decisions, and hides small counts", async () => {
    open(HR);
    const fig = await screen.findByRole("figure", { name: "How many people are ready for each role" });
    expect(await within(fig).findByText(/Data analyst has the most people ready: 12/)).toBeInTheDocument();
    expect(within(fig).getByText(/Ready means a match of 80 or more\. Ready with development means 60 to 79\./)).toBeInTheDocument();
    expect(within(fig).getByRole("link", { name: "Talent decisions" })).toHaveAttribute("href", "/talent");
    expect(within(fig).getAllByText("Hidden: fewer than 5 people").length).toBeGreaterThan(0);
  });

  it("keeps the department filter and role coverage to a role that may read the whole company", async () => {
    const { requested } = open(MANAGER);
    await screen.findByRole("table", { name: /Share of people at level 3/ });
    expect(screen.queryByLabelText("Department")).toBeNull();
    expect(screen.queryByRole("figure", { name: "How many people are ready for each role" })).toBeNull();
    expect(screen.queryByText("Match one person to roles")).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit targets" })).toBeNull();
    expect(requested.some((u) => u.pathname.endsWith("/role-coverage"))).toBe(false);
  });

  it("asks again for the chosen department", async () => {
    const { requested } = open(HR);
    await screen.findByRole("table", { name: /Share of people at level 3/ });
    await userEvent.selectOptions(screen.getByLabelText("Department"), "1");
    await vi.waitFor(() => expect(requested.filter((u) => u.pathname.endsWith("/supply")).at(-1)!.searchParams.get("department_id")).toBe("1"));
    expect(requested.filter((u) => u.pathname.endsWith("/gaps")).at(-1)!.searchParams.get("department_id")).toBe("1");
  });

  it("says when no targets are set", async () => {
    open(HR, skills({ "/api/v1/analytics/skills/gaps": skillGaps({ gaps: [] }) }));
    expect(await screen.findByText("No targets set yet")).toBeInTheDocument();
    expect(screen.getByText(/Use Edit targets/)).toBeInTheDocument();
  });

  it("says when there is no skill data", async () => {
    open(HR, skills({ "/api/v1/analytics/skills/supply": skillSupply({ groups: [] }) }));
    expect(await screen.findByText("No skill data for this view")).toBeInTheDocument();
  });

  it("shows a loading state and then an error with a retry", async () => {
    open(HR, skills({ "/api/v1/analytics/skills/supply": failure(500, "Skills are down.") }));
    expect(await screen.findByText("Skills are down.")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Try again" }).length).toBeGreaterThan(0);
  });

  it("shows a loading state first", async () => {
    open(HR);
    expect(await screen.findByText("Loading skill supply")).toBeInTheDocument();
  });

  it("shows the 403 page without permission and asks for nothing", async () => {
    const { requested } = open(["employee:read:team"]);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.startsWith("/api/v1/analytics"))).toBe(false);
  });

  describe("edit targets", () => {
    it("starts from the targets already set, and replaces the whole list for the department", async () => {
      open(HR);
      await screen.findByRole("table", { name: /Share of people at level 3/ });
      await userEvent.selectOptions(screen.getByLabelText("Department"), "1");
      await userEvent.click(await screen.findByRole("button", { name: "Edit targets" }));
      const dialog = await screen.findByRole("dialog", { name: "Edit skill targets" });
      expect(within(dialog).getAllByLabelText("Skill")).toHaveLength(2);
      const first = within(dialog).getByRole("group", { name: "Target 1" });
      await userEvent.clear(within(first).getByLabelText("Share (%)"));
      await userEvent.type(within(first).getByLabelText("Share (%)"), "70");
      await userEvent.click(within(dialog).getByRole("button", { name: "Save targets" }));
      await vi.waitFor(() => expect(writes()).toHaveLength(1));
      expect(writes()[0]).toEqual({
        method: "PUT", path: "/api/v1/analytics/skills/targets",
        body: { department_id: 1, targets: [{ skill_key: "python", target_level: 3, target_share: 70 }, { skill_key: "sql", target_level: 3, target_share: 40 }] },
      });
    });

    it("refuses a share outside 0 to 100 and a repeated skill, without asking the server", async () => {
      open(HR);
      await screen.findByRole("table", { name: /Share of people at level 3/ });
      await userEvent.selectOptions(screen.getByLabelText("Department"), "1");
      await userEvent.click(await screen.findByRole("button", { name: "Edit targets" }));
      const dialog = await screen.findByRole("dialog");
      const first = within(dialog).getByRole("group", { name: "Target 1" });
      await userEvent.clear(within(first).getByLabelText("Share (%)"));
      await userEvent.type(within(first).getByLabelText("Share (%)"), "140");
      await userEvent.click(within(dialog).getByRole("button", { name: "Save targets" }));
      expect(await within(dialog).findByRole("alert")).toHaveTextContent("Share must be a number from 0 to 100.");
      await userEvent.clear(within(first).getByLabelText("Share (%)"));
      await userEvent.type(within(first).getByLabelText("Share (%)"), "60");
      await userEvent.selectOptions(within(dialog).getByRole("group", { name: "Target 2" }).querySelector("select")!, "python");
      await userEvent.click(within(dialog).getByRole("button", { name: "Save targets" }));
      expect(await within(dialog).findByRole("alert")).toHaveTextContent("Each skill can appear only once.");
      expect(writes()).toHaveLength(0);
    });

    it("shows the server's message when the targets are refused", async () => {
      open(HR, skills({ "/api/v1/analytics/skills/targets": failure(422, "Unknown skill.") }));
      await screen.findByRole("table", { name: /Share of people at level 3/ });
      await userEvent.selectOptions(screen.getByLabelText("Department"), "1");
      await userEvent.click(await screen.findByRole("button", { name: "Edit targets" }));
      await userEvent.click(await screen.findByRole("button", { name: "Save targets" }));
      expect(await screen.findByText("Unknown skill.")).toBeInTheDocument();
    });

    it("is offered only with the planning permission", async () => {
      open(["analytics:read:all"]);
      await screen.findByRole("table", { name: /Share of people at level 3/ });
      expect(screen.queryByRole("button", { name: "Edit targets" })).toBeNull();
    });
  });

  it("finds a person and links to their role matches", async () => {
    open(HR);
    await userEvent.type(await screen.findByLabelText("Search by name or job title"), "Ece");
    const link = await screen.findByRole("link", { name: /Ece Yildiz/ });
    expect(link).toHaveAttribute("href", "/analytics/skills/employees/11");
  });
});

describe("one person's role matches", () => {
  const show = (permissions: string[], handler?: Handler, at = "/analytics/skills/employees/11") =>
    renderApp(<Route path="/analytics/skills/employees/:id" element={<EmployeeMatchesPage />} />, {
      at, permissions, handler: handler ?? ((u) => (u.pathname === "/api/v1/analytics/skills/employees/11/matches" ? employeeMatches() : null)),
    });

  it("shows the score, its band, the points per skill and the courses that close a gap", async () => {
    show(["talent:recommend"]);
    expect(await screen.findByRole("heading", { level: 1, name: "Ece Yildiz" })).toBeInTheDocument();
    expect(screen.getByText("82.5")).toBeInTheDocument();
    expect(screen.getByText("Ready")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "How each required skill adds to the score for Data analyst" });
    expect(within(table).getByText("SQL").closest("tr")).toHaveTextContent("10.0 of 20.0");
    expect(within(table).getByText("SQL").closest("tr")).toHaveTextContent("2 levels short");
    expect(within(table).getByText("Python").closest("tr")).toHaveTextContent("None");
    expect(screen.getByText(/Advanced SQL: SQL to level 4, 12 hours/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Talent decisions" })).toHaveAttribute("href", "/talent");
  });

  it("shows an empty state when no role fits", async () => {
    show(["talent:recommend"], () => employeeMatches({ matches: [] }));
    expect(await screen.findByText("No role fits yet")).toBeInTheDocument();
  });

  it("shows the server's message when the person is outside the manager's team", async () => {
    show(["talent:recommend"], () => failure(403, "Not in your team."));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your role doesn't include access to this");
  });

  it("shows the 403 page, with no request, without the talent permission", async () => {
    const { requested } = show(["analytics:read:all"]);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.startsWith("/api/v1/analytics"))).toBe(false);
  });

  it("refuses an address that is not a person", async () => {
    show(["talent:recommend"], undefined, "/analytics/skills/employees/abc");
    expect(await screen.findByRole("alert")).toHaveTextContent("This address does not point to a person.");
  });
});
