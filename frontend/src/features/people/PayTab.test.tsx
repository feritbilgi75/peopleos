import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { EmployeeFilePage } from "./EmployeeFilePage";
import { renderPeople, SELF_ID, type Call } from "./testHarness";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const file = (id: number) => ({
  id, first_name: "Ada", last_name: "Lovelace", job_title: "Software engineer", department_id: 2, department_name: "Engineering",
  work_email: "ada@corvane.example", location: "Istanbul", manager_id: null, status: "active", view: "full", relationship: "other",
  employee_number: "E-0009", hire_date: "2024-03-01", employment_type: "full_time", birth_date: "1990-05-04", phone: "+90 532 555 0101", home_city: "Izmir",
});
const pay = { annual_base: "1200000", currency: "TRY", bonus_target_pct: "10", pay_grade: "G6", effective_from: "2025-01-01" };

function open(permissions: string[], id = 9) {
  return renderPeople(<Route path="/people/:id" element={<EmployeeFilePage />} />, {
    at: `/people/${id}`,
    permissions,
    handler: (c: Call) => {
      const path = c.url.pathname;
      if (path === `/api/v1/hr/employees/${id}`) return file(id);
      if (path.endsWith("/compensation")) return pay;
      if (path.endsWith("/pay-history")) return { employee_id: id, changes: [], bonuses: [], deductions: [], data_notice: "Fictional demo data." };
      return [];
    },
  });
}

const tabs = () => screen.getAllByRole("tab").map((t) => t.textContent);

describe("employee file: Pay tab", () => {
  it("is missing for people who cannot read payroll", async () => {
    open(["directory:read", "employee:read:all", "compensation:read:all"]);
    await screen.findByRole("heading", { name: "Ada Lovelace" });
    expect(tabs()).not.toContain("Pay");
  });

  it("shows payroll readers the pay runs, and the salary only with compensation access", async () => {
    const user = userEvent.setup();
    open(["directory:read", "employee:read:all", "compensation:read:all", "payroll:read"]);
    await user.click(await screen.findByRole("tab", { name: "Pay" }));
    const panel = screen.getByRole("tabpanel");
    expect(await within(panel).findByText("Annual base", { selector: "dt" })).toBeInTheDocument();
    expect(within(panel).getByText(/1,200,000/)).toBeInTheDocument();
    expect(within(panel).getByRole("link", { name: /Open pay runs/ })).toHaveAttribute("href", "/payroll");
    expect(within(panel).getByRole("link", { name: /Benefit plans/ })).toHaveAttribute("href", "/payroll/benefits");
    expect(within(panel).queryByRole("link", { name: /My payslips/ })).toBeNull();
  });

  it("gives a payroll reader without compensation access the pay runs but never asks for the salary", async () => {
    const user = userEvent.setup();
    const { calls } = open(["directory:read", "employee:read:all", "payroll:read"]);
    await user.click(await screen.findByRole("tab", { name: "Pay" }));
    const panel = screen.getByRole("tabpanel");
    expect(within(panel).getByRole("link", { name: /Open pay runs/ })).toBeInTheDocument();
    expect(within(panel).getByText(/compensation access/)).toBeInTheDocument();
    expect(within(panel).queryByText("Annual base", { selector: "dt" })).toBeNull();
    expect(calls.some((c) => c.url.pathname.endsWith("/pay-history"))).toBe(false);
    expect(calls.some((c) => c.url.pathname.endsWith("/compensation"))).toBe(false);
  });

  it("points a person looking at their own file to their payslips", async () => {
    const user = userEvent.setup();
    open(["directory:read", "ess:use", "payroll:read"], SELF_ID);
    await user.click(await screen.findByRole("tab", { name: "Pay" }));
    expect(within(screen.getByRole("tabpanel")).getByRole("link", { name: /My payslips/ })).toHaveAttribute("href", "/me/payslips");
  });
});
