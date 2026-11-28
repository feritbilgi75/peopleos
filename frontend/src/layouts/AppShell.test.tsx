import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { AuthProvider } from "@/app/auth";
import { permissionsOf } from "@/test/roles";
import { AppShell } from "./AppShell";
import { GROUPS_KEY } from "./railGroups";

function renderAs(role: string, permissions: string[], unread = 0, at = "/") {
  const json = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", vi.fn((input: URL | string) =>
    String(input).includes("/notifications")
      ? json({ items: [], unread })
      : json({ id: 1, email: "u@corvane.example", display_name: "Test User", role, employee_id: 5, permissions }),
  ));
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route element={<AppShell />}>
              <Route path="*" element={<p>content</p>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => localStorage.clear());

describe("AppShell role-aware navigation (FR-PLAT-003)", () => {
  it("employee sees directory but no governance pages", async () => {
    renderAs("employee", ["directory:read"]);
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: /People directory/ })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: /Audit log/ })).toBeNull();
    expect(within(nav).queryByRole("link", { name: /System health/ })).toBeNull();
  });

  it("auditor sees the audit log but not the directory", async () => {
    renderAs("auditor", ["audit:read"]);
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: /Audit log/ })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: /People directory/ })).toBeNull();
  });

  it("all four HRM modules are always listed", async () => {
    renderAs("system_admin", ["system:metrics:read"]);
    const nav = await screen.findByRole("navigation", { name: "Main" });
    for (const name of ["Core HR", "Talent", "People analytics", "AI & automation"]) {
      expect(within(nav).getByRole("link", { name: new RegExp(name) })).toBeInTheDocument();
    }
    expect(within(nav).getByRole("link", { name: /System health/ })).toBeInTheDocument();
  });

  it("has a skip link and labelled landmarks", async () => {
    renderAs("employee", ["directory:read"]);
    expect(await screen.findByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Breadcrumb" })).toBeInTheDocument();
  });

  it("shows the unread notification count from the outbox inbox (FR-WORKFLOW-005)", async () => {
    renderAs("employee", ["directory:read", "experience:use"], 3);
    expect(await screen.findByRole("button", { name: "Notifications, 3 unread" })).toBeInTheDocument();
  });

  it("Module 4 pages follow permissions: employees see HR services but not approvals", async () => {
    renderAs("employee", ["directory:read", "experience:use"]);
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: /Ask HR/ })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: /Approvals/ })).toBeNull();
    expect(within(nav).queryByRole("link", { name: /Request types/ })).toBeNull();
  });
});

describe("a long menu folds, a short one does not", () => {
  it("an employee starts with the groups folded except the one they are in, and can open one", async () => {
    const user = userEvent.setup();
    renderAs("employee", permissionsOf("employee"));
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "People directory" })).toBeInTheDocument();
    const services = within(nav).getByRole("button", { name: /HR services/ });
    expect(services).toHaveAttribute("aria-expanded", "false");
    expect(within(nav).queryByRole("link", { name: "Ask HR" })).toBeNull();
    // A folded group still says how many pages it holds.
    expect(services).toHaveTextContent("6");

    await user.click(services);
    expect(services).toHaveAttribute("aria-expanded", "true");
    expect(within(nav).getByRole("link", { name: "Ask HR" })).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem(GROUPS_KEY) ?? "{}")["HR services"]).toBe(true);

    await user.click(services);
    expect(within(nav).queryByRole("link", { name: "Ask HR" })).toBeNull();
  });

  it("opens the group of the page you arrive on, even if the menu is long", async () => {
    renderAs("employee", permissionsOf("employee"), 0, "/performance/feedback");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("button", { name: /Talent/ })).toHaveAttribute("aria-expanded", "true");
    expect(within(nav).getByRole("link", { name: "Feedback" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("button", { name: /Core HR/ })).toHaveAttribute("aria-expanded", "false");
  });

  it("opens the group of a page that has no menu entry (the benefit plans belong to Payroll)", async () => {
    renderAs("hr_admin", permissionsOf("hr_admin"), 0, "/payroll/benefits");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("button", { name: /Core HR/ })).toHaveAttribute("aria-expanded", "true");
  });

  it("remembers a choice across visits", async () => {
    localStorage.setItem(GROUPS_KEY, JSON.stringify({ "HR services": true }));
    renderAs("employee", permissionsOf("employee"));
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Ask HR" })).toBeInTheDocument();
  });

  it("shows a short menu in full", async () => {
    renderAs("auditor", permissionsOf("auditor"));
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Audit log" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "AI & automation" })).toBeInTheDocument();
  });
});

describe("current page in the menu", () => {
  // Exactly one entry is current. A prefix match would also mark the shorter sibling
  // (/time with /time/team, /analytics with /analytics/forecast).
  it.each([
    ["/", "Overview"],
    ["/time", "My time"],
    ["/time/team", "Team time"],
    ["/analytics", "Indicators"],
    ["/analytics/forecast", "Forecast"],
    ["/analytics/attrition", "Attrition"],
    ["/analytics/attrition/models", "Attrition"],
    ["/analytics/indicators/headcount", "Indicators"],
    ["/analytics/scenarios/compare", "Scenarios"],
    ["/recruiting", "Hiring"],
    ["/recruiting/interviews", "Interviews"],
    ["/recruiting/candidates", "Hiring"],
    ["/lifecycle", "Joiners and leavers"],
    ["/lifecycle/tasks", "My tasks"],
    ["/performance", "Goals and reviews"],
    ["/performance/feedback", "Feedback"],
    ["/learning/certifications", "Learning"],
    ["/org/headcount", "Org chart"],
    ["/people/12", "People directory"],
  ])("%s marks only %s", async (at, label) => {
    renderAs("hr_admin", permissionsOf("hr_admin"), 0, at);
    const nav = await screen.findByRole("navigation", { name: "Main" });
    const current = within(nav).getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page");
    expect(current.map((l) => l.textContent)).toEqual([label]);
  });

  it("marks nothing on an address that is not a page", async () => {
    renderAs("hr_admin", permissionsOf("hr_admin"), 0, "/no/such/page");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getAllByRole("link").filter((l) => l.hasAttribute("aria-current"))).toEqual([]);
  });
});

describe("breadcrumb", () => {
  const trail = () => within(screen.getByRole("navigation", { name: "Breadcrumb" }));

  it.each([
    ["/people/12", "People directory", "Employee file"],
    ["/org/headcount", "Org chart", "Headcount"],
    ["/payroll/runs/3", "Payroll", "Pay run"],
    ["/recruiting/requisitions/9", "Hiring", "Requisition"],
    ["/learning/certifications", "Learning", "Certifications"],
    ["/careers/succession", "Careers", "Succession"],
    ["/analytics/scenarios/compare", "Scenarios", "Compare"],
  ])("%s reads %s, then %s", async (at, parent, page) => {
    renderAs("hr_admin", permissionsOf("hr_admin"), 0, at);
    await screen.findByRole("navigation", { name: "Main" });
    expect(trail().getByRole("link", { name: parent })).toBeInTheDocument();
    expect(trail().getByText(page)).toHaveAttribute("aria-current", "page");
    expect(trail().queryByText("Overview")).toBeNull();
  });

  it("names a page that has its own menu entry", async () => {
    renderAs("hr_admin", permissionsOf("hr_admin"), 0, "/analytics/forecast");
    await screen.findByRole("navigation", { name: "Main" });
    expect(trail().getByText("Forecast")).toHaveAttribute("aria-current", "page");
  });

  it("says so when the address is not a page", async () => {
    renderAs("employee", permissionsOf("employee"), 0, "/no/such/page");
    await screen.findByRole("navigation", { name: "Main" });
    expect(trail().getByText("Page not found")).toBeInTheDocument();
  });
});

describe("mobile navigation", () => {
  it("opens as a dialog with the same menu, puts focus on its close button and closes on Escape", async () => {
    const user = userEvent.setup();
    renderAs("employee", permissionsOf("employee"));
    await screen.findByRole("navigation", { name: "Main" });
    await user.click(screen.getByRole("button", { name: "Open navigation" }));
    const dialog = screen.getByRole("dialog", { name: "Navigation" });
    expect(within(dialog).getByRole("navigation", { name: "Main" })).toBeInTheDocument();
    // The group the person is in is open, so their own pages are one tap away.
    expect(within(dialog).getByRole("link", { name: "People directory" })).toBeInTheDocument();
    expect(within(dialog).getAllByRole("button", { name: "Close navigation" }).some((b) => b === document.activeElement)).toBe(true);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Navigation" })).toBeNull();
  });

  it("closes after choosing a page", async () => {
    const user = userEvent.setup();
    renderAs("employee", permissionsOf("employee"));
    await screen.findByRole("navigation", { name: "Main" });
    await user.click(screen.getByRole("button", { name: "Open navigation" }));
    const dialog = screen.getByRole("dialog", { name: "Navigation" });
    await user.click(within(dialog).getByRole("link", { name: "People directory" }));
    expect(screen.queryByRole("dialog", { name: "Navigation" })).toBeNull();
  });
});
