import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import { Route } from "react-router";
import { renderApp } from "@/test/render";
import { permissionsOf, type RoleName } from "@/test/roles";
import { screensFor } from "./screens";
import { ModulePage } from "./ModulePage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const feature = (key: string, name: string, status: string) => ({ key, name, pdf_ref: "§1.2.1", summary: `${name} summary.`, status });
const catalogue = (status: string, featureStatus = status) => ({
  scope_notice: "",
  platform: [],
  modules: [
    {
      key: "core-hr", number: 1, name: "Core HR & Workforce Administration", purpose: "Centralise employee information.", status,
      features: [feature("hris", "Employee information (HRIS)", featureStatus), feature("payroll", "Payroll & benefits", featureStatus), feature("ess", "Employee self-service", "architecture_only")],
    },
    { key: "experience", number: 4, name: "AI-Powered HR Experience", purpose: "Assistants.", status: "implemented", features: [feature("copilot", "HR Copilot", "implemented")] },
  ],
});

function open(role: RoleName, status: string, key = "core-hr", featureStatus?: string) {
  renderApp(<Route path="/modules/:key" element={<ModulePage />} />, {
    at: `/modules/${key}`,
    permissions: permissionsOf(role),
    handler: () => catalogue(status, featureStatus),
  });
}

describe("module page", () => {
  it("shows a built module as Implemented, with the features and statuses the API sends", async () => {
    open("employee", "implemented");
    expect(await screen.findByRole("heading", { name: "1. Core HR & Workforce Administration" })).toBeInTheDocument();
    expect(screen.getAllByText("Implemented").length).toBeGreaterThanOrEqual(3); // module, two features
    expect(screen.getByText("Employee information (HRIS)")).toBeInTheDocument();
    expect(screen.getByText(/built in this prototype/)).toBeInTheDocument();
    expect(screen.queryByText(/not built in this prototype/)).toBeNull();
    // Whatever the API says about one feature is shown for that feature.
    expect(screen.getByText("Architecture only")).toBeInTheDocument();
  });

  it("still labels a module the catalogue lists as architecture only", async () => {
    open("employee", "architecture_only");
    expect(await screen.findByText(/not built in this prototype/)).toBeInTheDocument();
    expect(screen.queryByText("Implemented")).toBeNull();
    expect(screen.queryByRole("list", { name: /Open Employee information/ })).toBeNull();
  });

  it("links a built feature to the screens this role can open, and no others", async () => {
    open("employee", "implemented");
    const hris = await screen.findByRole("list", { name: "Open Employee information (HRIS)" });
    expect(within(hris).getByRole("link", { name: "People directory" })).toHaveAttribute("href", "/directory");
    // Payroll is built, but an employee cannot open it: no list at all, not a dead link.
    expect(screen.queryByRole("list", { name: /Open Payroll/ })).toBeNull();
    cleanup();
    open("hr_admin", "implemented");
    const payroll = await screen.findByRole("list", { name: "Open Payroll & benefits" });
    expect(within(payroll).getByRole("link", { name: "Payroll" })).toHaveAttribute("href", "/payroll");
  });

  it("does not link a feature that is architecture only, even to a role that could open a page", async () => {
    open("hr_admin", "implemented");
    await screen.findByText("Employee self-service");
    expect(screen.queryByRole("list", { name: /Open Employee self-service/ })).toBeNull();
  });

  it("shows a partly built feature with its own label and the note on what is missing", async () => {
    renderApp(<Route path="/modules/:key" element={<ModulePage />} />, {
      at: "/modules/experience",
      permissions: permissionsOf("employee"),
      handler: () => ({
        scope_notice: "",
        platform: [],
        modules: [
          {
            key: "experience", number: 4, name: "AI-Powered HR Experience", purpose: "Assistants.", status: "implemented",
            features: [
              { ...feature("workflows", "Workflow automation", "partial"), note: "Not built: document processing (FR-WORKFLOW-012)." },
              feature("copilot", "HR Copilot", "implemented"),
            ],
          },
        ],
      }),
    });
    expect(await screen.findByText("Partly implemented")).toBeInTheDocument();
    expect(screen.getByText("Not built: document processing (FR-WORKFLOW-012).")).toBeInTheDocument();
    expect(screen.getByText(/built only in part/)).toBeInTheDocument();
    // The fully built feature carries no note.
    expect(screen.getAllByText(/Not built/)).toHaveLength(1);
  });

  it("keeps the RC-001 history on Module 4 and says the whole HRM is asked for", async () => {
    open("employee", "implemented", "experience");
    expect(await screen.findByText(/was read as this module \(RC-001, 24 November 2026\)/)).toBeInTheDocument();
    expect(screen.getByText(/The updated handout asks for the whole HRM/)).toBeInTheDocument();
  });

  it("says when the module does not exist", async () => {
    open("employee", "implemented", "no-such-module");
    expect(await screen.findByRole("heading", { name: /This page doesn't exist/ })).toBeInTheDocument();
  });
});

describe("screens of a feature", () => {
  const can = (role: RoleName) => (p: string) => (permissionsOf(role) as string[]).includes(p);
  it("follows the menu's permission rule", () => {
    expect(screensFor("time", can("employee") as never).map((s) => s.to)).toEqual(["/time", "/leave"]);
    expect(screensFor("time", can("manager") as never).map((s) => s.to)).toEqual(["/time", "/time/team", "/leave"]);
    expect(screensFor("scenarios", can("manager") as never)).toEqual([]);
    expect(screensFor("unknown-feature", can("hr_admin") as never)).toEqual([]);
  });
});
