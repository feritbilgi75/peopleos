import { expect, test, type Page } from "@playwright/test";
import { signIn } from "./helpers";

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

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

test.describe("Module 1: payroll", () => {
  test("specialist calculates, administrator approves, employee reads the payslip", async ({ page }) => {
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

  test("a manager cannot open payroll, and the API refuses too", async ({ page }) => {
    await signIn(page, "manager");
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: /^Payroll/ })).toHaveCount(0);
    await page.goto("/payroll");
    await expect(page.getByRole("heading", { name: /role doesn't include this page/ })).toBeVisible();
    expect((await page.request.get("/api/v1/hr/payroll/runs")).status()).toBe(403);
  });
});
