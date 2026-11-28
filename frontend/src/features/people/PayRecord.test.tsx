import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { EmployeeFilePage } from "./EmployeeFilePage";
import { apiError, jsonBody, renderPeople, SELF_ID, type Call } from "./testHarness";
import { decimalDifference, payProblem } from "./tabs/payWrites";
import { ApiError } from "@/services/api";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const file = (id: number) => ({
  id, first_name: "Ada", last_name: "Lovelace", job_title: "Software engineer", department_id: 2, department_name: "Engineering",
  work_email: "ada@corvane.example", location: "Istanbul", manager_id: null, status: "active", view: "full", relationship: "other",
  employee_number: "E-0009", hire_date: "2024-03-01", employment_type: "full_time", birth_date: "1990-05-04", phone: "+90 532 555 0101", home_city: "Izmir",
});
const comp = { annual_base: "1200000", currency: "TRY", bonus_target_pct: "10", pay_grade: "G6", effective_from: "2025-01-01" };

// Newest first, as the server sends it. 1200000.10 - 1000000.30 is where float arithmetic goes wrong.
const history = (over: Record<string, unknown> = {}) => ({
  employee_id: 9,
  changes: [
    { id: 3, effective_from: "2025-01-01", annual_base: "1200000.10", pay_grade: "G6", bonus_target_pct: "10.00", reason: "Annual review", recorded_at: "2024-12-20T09:00:00Z" },
    { id: 2, effective_from: "2024-07-01", annual_base: "1000000.30", pay_grade: "G5", bonus_target_pct: "8.00", reason: "Promotion", recorded_at: "2024-06-25T09:00:00Z" },
    { id: 1, effective_from: "2024-03-01", annual_base: "1000000.30", pay_grade: "G5", bonus_target_pct: "8.00", reason: "Hired", recorded_at: "2024-03-01T09:00:00Z" },
  ],
  bonuses: [
    { id: 11, employee_id: 9, period: "2025-03", amount: "25000.00", reason: "Project launch", locked: true },
    { id: 12, employee_id: 9, period: "2026-12", amount: "9000.50", reason: "Referral", locked: false },
  ],
  deductions: [
    { id: 21, employee_id: 9, kind: "union_fee", monthly_amount: "350.00", start_period: "2025-01", end_period: null },
    { id: 22, employee_id: 9, kind: "advance", monthly_amount: "2000.00", start_period: "2025-02", end_period: "2025-06" },
  ],
  data_notice: "Fictional demo data.",
  ...over,
});

const READ = ["directory:read", "employee:read:all", "compensation:read:all", "payroll:read"];
const MANAGE = [...READ, "payroll:manage"];
const empty = history({ changes: [], bonuses: [], deductions: [] });

function open(permissions: string[], { id = 9, read = history() as unknown, write }: { id?: number; read?: unknown; write?: (c: Call) => unknown } = {}) {
  return renderPeople(<Route path="/people/:id" element={<EmployeeFilePage />} />, {
    at: `/people/${id}`,
    permissions,
    handler: (c: Call) => {
      const path = c.url.pathname;
      if (c.method !== "GET") return write?.(c) ?? { id: 99 };
      if (path === `/api/v1/hr/employees/${id}`) return file(id);
      if (path.endsWith("/compensation")) return comp;
      if (path.endsWith("/pay-history")) return read;
      return [];
    },
  });
}

async function openPay(permissions: string[], options?: Parameters<typeof open>[1]) {
  const user = userEvent.setup();
  const view = open(permissions, options);
  await user.click(await screen.findByRole("tab", { name: "Pay" }));
  return { user, ...view };
}

/** The i-th item, or a failure that says so (the compiler does not know the list is long enough). */
const nth = <T,>(xs: T[], i = 0): T => {
  const x = xs[i];
  if (x === undefined) throw new Error(`Expected at least ${i + 1} items, got ${xs.length}.`);
  return x;
};

/** A pattern that matches the text whatever kind of space the money format puts after TRY. */
const text = (t: string) => new RegExp(`^${t.replace(/[.*+?^$()[\]\\]/g, "\\$&").replace(/ /g, "\\s")}`);

const section = (name: string) => screen.getByRole("region", { name });
const buttons = () => screen.queryAllByRole("button").map((b) => b.textContent?.trim());

describe("Pay tab: pay history, bonuses and deductions", () => {
  it("lists the pay history newest first, with the change from the record before it", async () => {
    await openPay(READ);
    const rows = within(await screen.findByRole("table", { name: "Pay history of Ada Lovelace" })).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(3);
    expect(within(nth(rows, 0)).getByText("1 Jan 2025")).toBeInTheDocument();
    expect(within(nth(rows, 0)).getByText("TRY 1,200,000.10")).toBeInTheDocument();
    // Exact decimal subtraction: 1200000.10 - 1000000.30
    expect(within(nth(rows, 0)).getAllByText("+TRY 199,999.80").length).toBeGreaterThan(0);
    expect(within(nth(rows, 0)).getByText("Annual review")).toBeInTheDocument();
    expect(within(nth(rows, 1)).getAllByText("No change in base").length).toBeGreaterThan(0);
    expect(within(nth(rows, 2)).getAllByText("First record").length).toBeGreaterThan(0);
  });

  it("lists bonuses and deductions with amounts as money and a text status", async () => {
    await openPay(READ);
    const bonuses = within(await screen.findByRole("table", { name: "Bonuses of Ada Lovelace" }));
    expect(bonuses.getByText("March 2025")).toBeInTheDocument();
    expect(bonuses.getByText("TRY 25,000.00")).toBeInTheDocument();
    expect(bonuses.getByText("In a pay run")).toBeInTheDocument();
    expect(bonuses.getByText("Waiting for its run")).toBeInTheDocument();
    const deductions = within(screen.getByRole("table", { name: "Deductions of Ada Lovelace" }));
    expect(deductions.getByText("Union fee")).toBeInTheDocument();
    expect(deductions.getByText("TRY 350.00")).toBeInTheDocument();
    expect(deductions.getByText("Ongoing")).toBeInTheDocument();
    expect(deductions.getByText("June 2025")).toBeInTheDocument();
  });

  it("says so when there is nothing to list", async () => {
    await openPay(READ, { read: empty });
    expect(await screen.findByText("No pay changes are recorded yet.")).toBeInTheDocument();
    expect(screen.getByText("No bonuses yet.")).toBeInTheDocument();
    expect(screen.getByText("No deductions yet.")).toBeInTheDocument();
  });

  it("explains a failed load and offers to try again", async () => {
    await openPay(READ, { read: apiError(500, "internal", "The server had a problem.") });
    expect(await screen.findByText("This didn't load")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows the ordinary notice when the server refuses the pay record", async () => {
    await openPay(READ, { read: apiError(403, "forbidden", "You do not have access to this resource.") });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });

  it("gives payroll readers the lists but no buttons that write", async () => {
    await openPay(READ);
    await screen.findByRole("table", { name: "Bonuses of Ada Lovelace" });
    expect(buttons()).not.toContain("Change pay");
    expect(buttons()).not.toContain("Add bonus");
    expect(buttons()).not.toContain("Add deduction");
  });

  it("gives payroll managers the three buttons", async () => {
    await openPay(MANAGE);
    expect(await screen.findByRole("button", { name: "Change pay" })).toBeInTheDocument();
    expect(within(section("Bonuses")).getByRole("button", { name: "Add bonus" })).toBeInTheDocument();
    expect(within(section("Deductions")).getByRole("button", { name: "Add deduction" })).toBeInTheDocument();
  });

  it("hides the buttons on the manager's own file", async () => {
    await openPay(MANAGE, { id: SELF_ID, read: history({ employee_id: SELF_ID }) });
    await screen.findByRole("table", { name: "Bonuses of Ada Lovelace" });
    expect(buttons()).not.toContain("Change pay");
    expect(buttons()).not.toContain("Add bonus");
  });
});

describe("Change pay", () => {
  it("checks the form before anything is sent", async () => {
    const { user, writes } = await openPay(MANAGE);
    await user.click(await screen.findByRole("button", { name: "Change pay" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Save pay change" }));
    expect(await within(dialog).findByText(/Enter a yearly base salary above zero/)).toBeInTheDocument();
    expect(within(dialog).getByText("Say why the pay changes.")).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("New annual base salary (TRY)"), "12,5");
    await user.type(within(dialog).getByLabelText("Reason"), "Review");
    await user.clear(within(dialog).getByLabelText("Bonus target (%)"));
    await user.type(within(dialog).getByLabelText("Bonus target (%)"), "120");
    await user.click(within(dialog).getByRole("button", { name: "Save pay change" }));
    expect(await within(dialog).findByText(/Enter a yearly base salary above zero/)).toBeInTheDocument();
    expect(within(dialog).getByText(/percentage from 0 to 100/)).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("starts from the current grade and bonus target, sends the change and shows the new record", async () => {
    const { user, writes, calls } = await openPay(MANAGE, {
      write: (c) => ({ id: 4, ...jsonBody(c) }),
    });
    await user.click(await screen.findByRole("button", { name: "Change pay" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByLabelText("Pay grade")).toHaveValue("G6");
    expect(within(dialog).getByLabelText("Bonus target (%)")).toHaveValue("10");
    await user.clear(within(dialog).getByLabelText("Effective from"));
    await user.type(within(dialog).getByLabelText("Effective from"), "2026-01-01");
    await user.type(within(dialog).getByLabelText("New annual base salary (TRY)"), "1300000");
    await user.clear(within(dialog).getByLabelText("Pay grade"));
    await user.type(within(dialog).getByLabelText("Pay grade"), "G7");
    await user.clear(within(dialog).getByLabelText("Bonus target (%)"));
    await user.type(within(dialog).getByLabelText("Bonus target (%)"), "12.5");
    await user.type(within(dialog).getByLabelText("Reason"), "Promotion to lead");
    await user.click(within(dialog).getByRole("button", { name: "Save pay change" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    const w = nth(writes());
    expect(w.method).toBe("POST");
    expect(w.url.pathname).toBe("/api/v1/hr/payroll/employees/9/pay-changes");
    expect(jsonBody(w)).toEqual({ effective_from: "2026-01-01", annual_base: "1300000", pay_grade: "G7", bonus_target_pct: "12.5", reason: "Promotion to lead" });
    // The dialog closes and the pay record and current salary are asked for again.
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await vi.waitFor(() => expect(calls.filter((c) => c.url.pathname.endsWith("/pay-history")).length).toBeGreaterThan(1));
    expect(calls.filter((c) => c.url.pathname.endsWith("/compensation")).length).toBeGreaterThan(1);
  });

  it("says that nobody changes their own pay when the server refuses with 403", async () => {
    const { user } = await openPay(MANAGE, { write: () => apiError(403, "forbidden", "You do not have access to this resource.") });
    await user.click(await screen.findByRole("button", { name: "Change pay" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("New annual base salary (TRY)"), "1300000");
    await user.type(within(dialog).getByLabelText("Reason"), "Review");
    await user.click(within(dialog).getByRole("button", { name: "Save pay change" }));
    expect(await within(dialog).findByText(/Nobody can change their own pay/)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("shows the server's sentence when the change would start before the hire date", async () => {
    const { user } = await openPay(MANAGE, { write: () => apiError(422, "before_hire", "The change cannot start before the hire date.") });
    await user.click(await screen.findByRole("button", { name: "Change pay" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("New annual base salary (TRY)"), "1300000");
    await user.type(within(dialog).getByLabelText("Reason"), "Review");
    await user.click(within(dialog).getByRole("button", { name: "Save pay change" }));
    expect(await within(dialog).findByText("The change cannot start before the hire date.")).toBeInTheDocument();
  });
});

describe("Add bonus", () => {
  it("rejects a month that is not YYYY-MM and an amount of zero", async () => {
    const { user, writes } = await openPay(MANAGE);
    await user.click(within(await screen.findByRole("region", { name: "Bonuses" })).getByRole("button", { name: "Add bonus" }));
    const dialog = screen.getByRole("dialog");
    await user.clear(within(dialog).getByLabelText("Paid in"));
    await user.type(within(dialog).getByLabelText("Paid in"), "2026-13");
    await user.type(within(dialog).getByLabelText("Amount (TRY)"), "0");
    await user.click(within(dialog).getByRole("button", { name: "Add bonus" }));
    expect(await within(dialog).findByText(/as YYYY-MM/)).toBeInTheDocument();
    expect(within(dialog).getByText(/above zero/)).toBeInTheDocument();
    expect(within(dialog).getByText("Say what the bonus is for.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("sends the bonus for this employee", async () => {
    const { user, writes } = await openPay(MANAGE);
    await user.click(within(await screen.findByRole("region", { name: "Bonuses" })).getByRole("button", { name: "Add bonus" }));
    const dialog = screen.getByRole("dialog");
    await user.clear(within(dialog).getByLabelText("Paid in"));
    await user.type(within(dialog).getByLabelText("Paid in"), "2026-12");
    await user.type(within(dialog).getByLabelText("Amount (TRY)"), "7500.50");
    await user.type(within(dialog).getByLabelText("Reason"), "Year-end");
    await user.click(within(dialog).getByRole("button", { name: "Add bonus" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(nth(writes()).url.pathname).toBe("/api/v1/hr/payroll/bonuses");
    expect(jsonBody(nth(writes()))).toEqual({ employee_id: 9, period: "2026-12", amount: "7500.50", reason: "Year-end" });
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("explains a locked month (409 run_locked) and keeps the dialog open", async () => {
    const { user } = await openPay(MANAGE, { write: () => apiError(409, "run_locked", "The payroll run for this period is approved and locked.") });
    await user.click(within(await screen.findByRole("region", { name: "Bonuses" })).getByRole("button", { name: "Add bonus" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Amount (TRY)"), "500");
    await user.type(within(dialog).getByLabelText("Reason"), "Late");
    await user.click(within(dialog).getByRole("button", { name: "Add bonus" }));
    expect(await within(dialog).findByText(/already approved and locked. Choose a month that is still open/)).toBeInTheDocument();
  });

  it("explains a repeated entry (409 duplicate)", async () => {
    const { user } = await openPay(MANAGE, { write: () => apiError(409, "duplicate", "Duplicate.") });
    await user.click(within(await screen.findByRole("region", { name: "Bonuses" })).getByRole("button", { name: "Add bonus" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Amount (TRY)"), "500");
    await user.type(within(dialog).getByLabelText("Reason"), "Again");
    await user.click(within(dialog).getByRole("button", { name: "Add bonus" }));
    expect(await within(dialog).findByText(/already recorded/)).toBeInTheDocument();
  });
});

describe("Add deduction", () => {
  it("rejects a last month before the first month", async () => {
    const { user, writes } = await openPay(MANAGE);
    await user.click(within(await screen.findByRole("region", { name: "Deductions" })).getByRole("button", { name: "Add deduction" }));
    const dialog = screen.getByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText("Kind"), "garnishment");
    await user.type(within(dialog).getByLabelText("Amount each month (TRY)"), "800");
    await user.clear(within(dialog).getByLabelText("From"));
    await user.type(within(dialog).getByLabelText("From"), "2026-06");
    await user.type(within(dialog).getByLabelText("Until (optional)"), "2026-01");
    await user.click(within(dialog).getByRole("button", { name: "Add deduction" }));
    expect(await within(dialog).findByText("The last month is before June 2026.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("sends an ongoing deduction with no end month", async () => {
    const { user, writes } = await openPay(MANAGE);
    await user.click(within(await screen.findByRole("region", { name: "Deductions" })).getByRole("button", { name: "Add deduction" }));
    const dialog = screen.getByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText("Kind"), "union_fee");
    await user.type(within(dialog).getByLabelText("Amount each month (TRY)"), "350");
    await user.clear(within(dialog).getByLabelText("From"));
    await user.type(within(dialog).getByLabelText("From"), "2026-12");
    await user.click(within(dialog).getByRole("button", { name: "Add deduction" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(nth(writes()).url.pathname).toBe("/api/v1/hr/payroll/deductions");
    expect(jsonBody(nth(writes()))).toEqual({ employee_id: 9, kind: "union_fee", monthly_amount: "350", start_period: "2026-12", end_period: null });
  });

  it("explains a locked month (409) in the dialog", async () => {
    const { user } = await openPay(MANAGE, { write: () => apiError(409, "run_locked", "locked") });
    await user.click(within(await screen.findByRole("region", { name: "Deductions" })).getByRole("button", { name: "Add deduction" }));
    const dialog = screen.getByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText("Kind"), "other");
    await user.type(within(dialog).getByLabelText("Amount each month (TRY)"), "100");
    await user.click(within(dialog).getByRole("button", { name: "Add deduction" }));
    expect(await within(dialog).findByText(/already approved and locked/)).toBeInTheDocument();
  });
});

describe("Change pay in a locked month", () => {
  it("explains a 409 period_locked and suggests a later date", async () => {
    const { user } = await openPay(MANAGE, { write: () => apiError(409, "period_locked", "The change reaches a period whose payroll run is approved and locked.") });
    await user.click(await screen.findByRole("button", { name: "Change pay" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("New annual base salary (TRY)"), "1300000");
    await user.type(within(dialog).getByLabelText("Reason"), "Backdated");
    await user.click(within(dialog).getByRole("button", { name: "Save pay change" }));
    expect(await within(dialog).findByText(/Choose a later effective date/)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});

describe("Remove a bonus or a deduction", () => {
  const noContent = () => new Response(null, { status: 204 });

  it("offers Remove only to payroll managers, and not on their own file", async () => {
    const reader = await openPay(READ);
    await screen.findByRole("table", { name: "Bonuses of Ada Lovelace" });
    expect(screen.queryAllByRole("button", { name: /^Remove/ })).toHaveLength(0);
    expect(reader.writes()).toHaveLength(0);
    cleanup();
    vi.unstubAllGlobals();
    await openPay(MANAGE, { id: SELF_ID, read: history({ employee_id: SELF_ID }) });
    await screen.findByRole("table", { name: "Bonuses of Ada Lovelace" });
    expect(screen.queryAllByRole("button", { name: /^Remove/ })).toHaveLength(0);
  });

  it("asks first, sends nothing until confirmed, then removes the bonus and reloads the record", async () => {
    const { user, writes, calls } = await openPay(MANAGE, { write: noContent });
    await user.click(await screen.findByRole("button", { name: text("Remove bonus of TRY 9,000.50 for December 2026") }));
    const dialog = screen.getByRole("dialog", { name: "Remove this bonus?" });
    expect(within(dialog).getByText(/Bonus of TRY\s9,000\.50 for December 2026/)).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "Remove bonus" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(nth(writes()).method).toBe("DELETE");
    expect(nth(writes()).url.pathname).toBe("/api/v1/hr/payroll/bonuses/12");
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await vi.waitFor(() => expect(calls.filter((c) => c.url.pathname.endsWith("/pay-history")).length).toBeGreaterThan(1));
  });

  it("cancelling the confirmation sends nothing", async () => {
    const { user, writes } = await openPay(MANAGE, { write: noContent });
    await user.click(await screen.findByRole("button", { name: text("Remove bonus of TRY 25,000.00") }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(writes()).toHaveLength(0);
  });

  it("removes a deduction through its own address", async () => {
    const { user, writes } = await openPay(MANAGE, { write: noContent });
    await user.click(await screen.findByRole("button", { name: text("Remove union fee of TRY 350.00") }));
    await user.click(within(screen.getByRole("dialog", { name: "Remove this deduction?" })).getByRole("button", { name: "Remove deduction" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(nth(writes()).method).toBe("DELETE");
    expect(nth(writes()).url.pathname).toBe("/api/v1/hr/payroll/deductions/21");
  });

  it("says the month is locked (409 period_locked) and keeps the dialog open", async () => {
    const { user } = await openPay(MANAGE, { write: () => apiError(409, "period_locked", "The payroll run for this period is locked.") });
    await user.click(await screen.findByRole("button", { name: text("Remove bonus of TRY 25,000.00") }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Remove bonus" }));
    expect(await within(dialog).findByText(/already approved and locked, so it can.t be removed/)).toBeInTheDocument();
  });

  it("says nobody removes their own pay entries (403)", async () => {
    const { user } = await openPay(MANAGE, { write: () => apiError(403, "forbidden", "You do not have access to this resource.") });
    await user.click(await screen.findByRole("button", { name: /^Remove union fee/ }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Remove deduction" }));
    expect(await within(dialog).findByText(/Nobody can change their own pay/)).toBeInTheDocument();
  });
});

describe("decimal helpers", () => {
  it("subtracts money as exact decimals", () => {
    expect(decimalDifference("1200000.10", "1000000.30")).toBe("199999.80");
    expect(decimalDifference("9999999999.99", "0.01")).toBe("9999999999.98");
    expect(decimalDifference("100", "250.5")).toBe("-150.50");
    expect(decimalDifference("5.00", "5")).toBe("0.00");
    expect(decimalDifference("x", "5")).toBeNull();
  });

  it("keeps the server's own words for other failures", () => {
    expect(payProblem(new ApiError(422, "before_hire", "The change cannot start before the hire date.")).message).toBe("The change cannot start before the hire date.");
    expect(payProblem(new ApiError(409, "period_locked", "x"), "change").message).toMatch(/later effective date/);
    expect(payProblem(new ApiError(409, "period_locked", "x"), "remove").message).toMatch(/can.t be removed/);
    expect(payProblem(new ApiError(409, "something_new", "Another conflict.")).message).toBe("Another conflict.");
  });
});
