import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { AuthProvider } from "@/app/auth";
import { AppShell } from "./AppShell";

function renderAs(role: string, permissions: string[], unread = 0) {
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
        <MemoryRouter>
          <Routes>
            <Route element={<AppShell />}>
              <Route index element={<p>content</p>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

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
