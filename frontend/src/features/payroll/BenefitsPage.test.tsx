import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { renderApp } from "@/test/render";
import { BenefitsPage } from "./BenefitsPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const plan = (id: number, code: string, name: string, active = true) => ({
  id, code, name, kind: "meal", monthly_value: "1200.00", employer_cost: "1200.00", taxable: false, active,
});
const enrolment = { id: 9, employee_id: 21, plan_id: 1, plan_code: "MEAL", plan_name: "Meal card", kind: "meal", monthly_value: "1200.00", taxable: false, start_period: "2026-03", end_period: null };
const person = { id: 21, first_name: "Ayla", last_name: "Demir", job_title: "Software Engineer", department_name: "Engineering", location: "Istanbul" };

function open(permissions: string[]) {
  return renderApp(<Route path="/" element={<BenefitsPage />} />, {
    permissions,
    handler: (url) => {
      if (url.pathname === "/api/v1/hr/payroll/benefit-plans") return [plan(1, "MEAL", "Meal card"), plan(2, "OLD_GYM", "Gym", false)];
      if (url.pathname === "/api/v1/directory/employees") return { items: [person], total: 1, limit: 6, offset: 0 };
      if (url.pathname === "/api/v1/hr/payroll/employees/21/benefits") return [enrolment];
      return null;
    },
  });
}

describe("benefit plans and enrolments", () => {
  it("lists plans with a text status and offers editing only to payroll:manage", async () => {
    open(["payroll:read", "payroll:manage"]);
    const meal = (await screen.findByText("MEAL")).closest("tr")!;
    expect(within(meal).getByText("Active")).toBeInTheDocument();
    expect(within(meal).getByRole("button", { name: "Deactivate Meal card" })).toBeInTheDocument();
    expect(within(screen.getByText("OLD_GYM").closest("tr")!).getByText("Inactive")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /New plan/ })).toBeInTheDocument();
  });

  it("is read-only with payroll:read alone", async () => {
    open(["payroll:read"]);
    await screen.findByText("MEAL");
    expect(screen.queryByRole("button", { name: /New plan/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Deactivate/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Edit/ })).toBeNull();
  });

  it("validates a new plan before calling the server", async () => {
    const { requested } = open(["payroll:read", "payroll:manage"]);
    await userEvent.click(await screen.findByRole("button", { name: /New plan/ }));
    await userEvent.type(await screen.findByLabelText("Code"), "meal card");
    await userEvent.click(screen.getByRole("button", { name: "Create plan" }));
    expect(await screen.findByText(/Use capital letters, digits and underscores, for example/)).toBeInTheDocument();
    expect(screen.getByText("Give the plan a name.")).toBeInTheDocument();
    expect(screen.getAllByText("Enter an amount such as 1200 or 1200.50.")).toHaveLength(2);
    expect(requested.filter((u) => u.pathname.endsWith("/benefit-plans"))).toHaveLength(1); // the list GET only
  });

  it("finds an employee and shows their enrolments, with End for open ones", async () => {
    open(["payroll:read", "payroll:manage"]);
    await userEvent.type(await screen.findByLabelText("Find an employee"), "ayla");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    await userEvent.click(await screen.findByRole("button", { name: /Ayla Demir/ }));
    const row = (await screen.findByText("Meal card", { selector: "span.font-\\[560\\]" })).closest("tr")!;
    expect(within(row).getByText("Ongoing")).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "End Meal card" })).toBeInTheDocument();
    // Only active plans can be chosen for a new enrolment.
    const choose = screen.getByLabelText("Enrol in");
    expect(within(choose).queryByRole("option", { name: "Gym" })).toBeNull();
    expect(within(choose).getByRole("option", { name: "Meal card" })).toBeInTheDocument();
  });
});
