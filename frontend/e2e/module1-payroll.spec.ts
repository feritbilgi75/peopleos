import { expect, test, type Page } from "@playwright/test";
import { apiAs, signIn } from "./helpers";

/**
 * Module 1 payroll end to end (WP-1d): the HR specialist opens and calculates a period, the HR
 * administrator approves it (two people on every run), the employee reads her payslip, and a
 * manager is turned away. Runs against the live stack with the seeded demo accounts.
 *
 * Payroll rules are per calendar year (a run cannot be added before a later one of the same
 * year, and an earlier open run blocks approval), so the test uses January of a far-future
 * year picked from the clock. A rerun on the same database gets a different year and never
 * collides with the seeded 2026 runs.
 */
const year = 2100 + (Math.floor(Date.now() / 1000) % 7000);
const period = `${year}-01`;
const label = `January ${year}`;
const run = Date.now().toString(36);

/** A fresh employee, so the pay record under test starts empty on any database. */
async function newEmployee() {
  const hr = await apiAs("hr_specialist");
  const departments = (await (await hr.get("/api/v1/directory/departments")).json()) as { id: number }[];
  const res = await hr.post("/api/v1/hr/employees", {
    first_name: "Pay",
    last_name: `Record${run}`,
    work_email: `pay.record.${run}@corvane.example`,
    job_title: "Support analyst",
    department_id: departments[0]!.id,
    location: "Istanbul",
    employment_type: "full_time",
    birth_date: "1992-03-14",
    phone: "+90 532 555 0143",
    home_city: "Izmir",
    contract_type: "permanent",
    start_date: "2025-01-06",
  });
  expect(res.status()).toBe(201);
  const person = (await res.json()) as { id: number };
  await hr.dispose();
  return person;
}

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

test.describe("Module 1: payroll", () => {
  test("specialist calculates, administrator approves, employee reads the payslip", async ({ page }) => {
    test.slow(); // a long multi-user flow: 16.6 s on the CI runner against a 30 s limit
    // The HR specialist can manage runs but not approve them.
    await signIn(page, "hr_specialist");
    await page.goto("/payroll");
    await expect(page.getByRole("heading", { name: "Payroll", level: 1 })).toBeVisible();
    await page.getByRole("button", { name: "New period" }).click();
    await page.getByLabel("Period", { exact: true }).fill(period);
    await page.getByRole("button", { name: "Create period" }).click();
    await expect(page.getByRole("heading", { name: `Payroll, ${label}`, level: 1 })).toBeVisible();
    await expect(page.getByText("Draft", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Calculate" }).click();
    await expect(page.getByText("Calculated, awaiting approval").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Recalculate" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
    // Keyboard only: the employee name is a real button that opens the payslip sheet.
    await page.getByRole("table", { name: "Payslips in this run" }).getByRole("button").first().press("Enter");
    await expect(page.getByRole("dialog", { name: new RegExp(`Payslip, ${label}`) })).toBeVisible();
    await page.keyboard.press("Escape");
    await signOut(page);

    // The HR administrator approves what the specialist calculated.
    await signIn(page, "hr_admin");
    await page.goto("/payroll");
    await page.getByRole("link", { name: label }).click();
    await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeEnabled();
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    await page.getByRole("button", { name: "Approve payroll" }).click();
    await expect(page.getByText("Approved and locked.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Recalculate" })).toHaveCount(0);

    await page.getByRole("link", { name: /Statutory report/ }).click();
    await expect(page.getByRole("heading", { name: `Statutory report, ${label}`, level: 1 })).toBeVisible();
    await expect(page.getByRole("rowheader", { name: "Total" })).toBeVisible();
    await signOut(page);

    // The employee sees her own payslip, and only now that the run is approved.
    await signIn(page, "employee");
    await page.goto("/me/payslips");
    await expect(page.getByRole("heading", { name: "My payslips", level: 1 })).toBeVisible();
    await page.getByRole("button", { name: label }).click();
    const dialog = page.getByRole("dialog", { name: new RegExp(`Payslip, ${label}`) });
    await expect(dialog.getByText("Net pay")).toBeVisible();
    await expect(dialog.getByText(/Fictional demo data/)).toBeVisible();
  });

  test("HR specialist changes pay and adds a bonus and a deduction: each shows in the Pay tab", async ({ page }) => {
    const person = await newEmployee();
    await signIn(page, "hr_specialist");
    await page.goto(`/people/${person.id}?tab=pay`);
    await expect(page.getByRole("heading", { name: "Pay history", level: 2 })).toBeVisible();

    await page.getByRole("button", { name: "Change pay" }).click();
    const change = page.getByRole("dialog", { name: "Change pay" });
    // A change that starts in or before an approved period is refused (409 period_locked), and the
    // test above approves a far-future run. Start after every year that test can pick (max 9099).
    await change.getByLabel("Effective from").fill("9999-12-01");
    await change.getByLabel("New annual base salary (TRY)").fill("1234567");
    await change.getByLabel("Pay grade").fill("G4");
    await change.getByLabel("Bonus target (%)").fill("12.5");
    await change.getByLabel("Reason").fill("Annual review");
    await change.getByRole("button", { name: "Save pay change" }).click();
    const history = page.getByRole("table", { name: /^Pay history of / });
    await expect(history.getByText("TRY 1,234,567.00").first()).toBeVisible();
    await expect(history.getByText("Annual review")).toBeVisible();

    await page.getByRole("button", { name: "Add bonus" }).click();
    const bonus = page.getByRole("dialog", { name: "Add bonus" });
    await bonus.getByLabel("Paid in").fill(`${year}-06`);
    await bonus.getByLabel("Amount (TRY)").fill("4500.50");
    await bonus.getByLabel("Reason").fill("Project launch");
    await bonus.getByRole("button", { name: "Add bonus" }).click();
    const bonuses = page.getByRole("table", { name: /^Bonuses of / });
    await expect(bonuses.getByText("TRY 4,500.50")).toBeVisible();
    await expect(bonuses.getByText("Project launch")).toBeVisible();

    // Removing the bonus asks first, then it is gone from the list.
    await bonuses.getByRole("button", { name: /^Remove bonus of / }).click();
    const confirm = page.getByRole("dialog", { name: "Remove this bonus?" });
    await confirm.getByRole("button", { name: "Remove bonus" }).click();
    await expect(confirm).toHaveCount(0);
    await expect(bonuses.getByText("Project launch")).toHaveCount(0);
    await expect(page.getByText("No bonuses yet.")).toBeVisible();

    await page.getByRole("button", { name: "Add deduction" }).click();
    const deduction = page.getByRole("dialog", { name: "Add deduction" });
    await deduction.getByLabel("Kind").selectOption("union_fee");
    await deduction.getByLabel("Amount each month (TRY)").fill("350");
    await deduction.getByLabel("From").fill(`${year}-06`);
    await deduction.getByRole("button", { name: "Add deduction" }).click();
    const deductions = page.getByRole("table", { name: /^Deductions of / });
    await expect(deductions.getByText("Union fee")).toBeVisible();
    await expect(deductions.getByText("TRY 350.00")).toBeVisible();
  });

  test("a manager cannot open payroll, and the API refuses too", async ({ page }) => {
    await signIn(page, "manager");
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: /^Payroll/ })).toHaveCount(0);
    await page.goto("/payroll");
    await expect(page.getByRole("heading", { name: /role doesn't include this page/ })).toBeVisible();
    expect((await page.request.get("/api/v1/hr/payroll/runs")).status()).toBe(403);
  });
});
