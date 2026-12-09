import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { renderApp } from "@/test/render";
import { RunDetailPage } from "./RunDetailPage";
import { payslip, run, runSlip } from "./testData";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const detail = (status: string, extra: Record<string, unknown> = {}) => ({
  ...run(7, "2026-11", status, extra),
  payslips: status === "draft" ? [] : [runSlip(1, "Ayla Demir"), runSlip(2, "Mert Kaya")],
});

/** Opens /payroll/runs/7 as the stubbed user (user id 1, see renderApp). */
function open(body: unknown, permissions: string[], extra: (url: URL) => unknown = () => null) {
  return renderApp(<Route path="/payroll/runs/:id" element={<RunDetailPage />} />, {
    at: "/payroll/runs/7",
    permissions,
    handler: (url) => (url.pathname === "/api/v1/hr/payroll/runs/7" ? body : extra(url)),
  });
}

/** The method and JSON body of the first call whose URL ends with `suffix`. */
function sent(suffix: string) {
  const call = vi.mocked(fetch).mock.calls.find(([u]) => String(u).endsWith(suffix));
  const init = call?.[1] as RequestInit | undefined;
  return { method: init?.method, body: init?.body ? JSON.parse(String(init.body)) : undefined };
}

describe("payroll run: four-eyes approval", () => {
  it("disables Approve for the person who calculated the run and says why", async () => {
    open(detail("calculated", { calculated_by_user_id: 1 }), ["payroll:read", "payroll:manage", "payroll:approve"]);
    const approve = await screen.findByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled();
    const why = screen.getByText(/You calculated this run, so you cannot approve it/);
    expect(approve).toHaveAttribute("aria-describedby", why.id);
    expect(screen.getByText(/by you/)).toBeInTheDocument();
  });

  it("lets someone else approve, and sends the version they reviewed", async () => {
    open(detail("calculated", { calculated_by_user_id: 2, version: 4 }), ["payroll:read", "payroll:approve"], (url) =>
      url.pathname.endsWith("/approve") ? run(7, "2026-11", "approved", { version: 4 }) : null);
    const approve = await screen.findByRole("button", { name: "Approve" });
    expect(approve).toBeEnabled();
    await userEvent.click(approve);
    await userEvent.click(await screen.findByRole("button", { name: "Approve payroll" }));
    await vi.waitFor(() => expect(sent("/payroll/runs/7/approve")).toEqual({ method: "POST", body: { version: 4 } }));
  });

  it("shows the server's reason when approval is refused, and keeps the page", async () => {
    open(detail("calculated", { calculated_by_user_id: 2 }), ["payroll:read", "payroll:approve"], (url) =>
      url.pathname.endsWith("/approve")
        ? new Response(JSON.stringify({ error: { code: "previous_run_open", message: "An earlier run of this year is not approved." } }), { status: 409, headers: { "Content-Type": "application/json" } })
        : null);
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await userEvent.click(await screen.findByRole("button", { name: "Approve payroll" }));
    expect(await screen.findByText("An earlier run of this year is not approved.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Payroll, November 2026" })).toBeInTheDocument();
  });
});

describe("payroll run: calculate and read", () => {
  it("offers Calculate on a draft and explains the empty payslip table", async () => {
    open(detail("draft"), ["payroll:read", "payroll:manage", "payroll:approve"]);
    expect(await screen.findByRole("button", { name: "Calculate" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByText(/Nothing calculated yet/)).toBeInTheDocument();
  });

  it("offers Recalculate once calculated, and none of it without payroll:manage", async () => {
    open(detail("calculated", { calculated_by_user_id: 2 }), ["payroll:read"]);
    await screen.findByText("Calculated, awaiting approval", { selector: "span" });
    expect(screen.queryByRole("button", { name: /alculate/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("calls calculate and refreshes", async () => {
    open(detail("calculated", { calculated_by_user_id: 2 }), ["payroll:read", "payroll:manage"], (url) =>
      url.pathname.endsWith("/calculate") ? run(7, "2026-11", "calculated") : null);
    await userEvent.click(await screen.findByRole("button", { name: "Recalculate" }));
    await vi.waitFor(() => expect(sent("/payroll/runs/7/calculate").method).toBe("POST"));
  });

  it("opens a payslip from the name button with masked bank details", async () => {
    open(detail("approved"), ["payroll:read"], (url) => (url.pathname === "/api/v1/hr/payroll/payslips/1" ? payslip(1) : null));
    await userEvent.click(await screen.findByRole("button", { name: "Ayla Demir" }));
    const dialog = await screen.findByRole("dialog", { name: /Payslip, November 2026/ });
    expect(await within(dialog).findByText("Base salary")).toBeInTheDocument();
    expect(within(dialog).getByText("Employer contributions, not taken from pay")).toBeInTheDocument();
    expect(within(dialog).getByText("**** 1234")).toBeInTheDocument();
  });

  it("shows overtime pay as its own earnings line (FR-PAY-009)", async () => {
    open(detail("approved"), ["payroll:read"], (url) => (url.pathname === "/api/v1/hr/payroll/payslips/1" ? payslip(1) : null));
    await userEvent.click(await screen.findByRole("button", { name: "Ayla Demir" }));
    const dialog = await screen.findByRole("dialog", { name: /Payslip, November 2026/ });
    const earnings = await within(dialog).findByRole("region", { name: "Earnings" });
    const overtime = within(earnings).getByText("Overtime, 3:00 h at 1.5x");
    expect(overtime.nextElementSibling?.textContent).toMatch(/900\.00/);
    expect(within(earnings).getByText("Base salary")).toBeInTheDocument();
  });

  it("links an approved run to its statutory report only with payroll:report", async () => {
    open(detail("approved"), ["payroll:read", "payroll:report"]);
    expect(await screen.findByRole("link", { name: /Statutory report/ })).toHaveAttribute("href", "/payroll/runs/7/report");
    cleanup();
    open(detail("approved"), ["payroll:read"]);
    await screen.findByText("Approved and locked.");
    expect(screen.queryByRole("link", { name: /Statutory report/ })).toBeNull();
  });
});
