import { expect, test, type Page } from "@playwright/test";
import { apiAs, numberedShot, signIn, toast } from "./helpers";
import { currentWeekKey, shiftWeek, weekLabel } from "../src/features/time/weeks";

/**
 * Module 1 time, leave and flexible work, end to end. Written for the live stack; run it
 * with the servers up (see playwright.config.ts). Not run in the work package that wrote it.
 * Data is made unique per run: a free past week is searched for, and reasons carry the run id.
 */
const run = Date.now().toString(36);

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

/** The first week at least nine weeks back (older than the seeded detail) that is still empty. */
async function freeWeek(role: "employee", employeeId: number): Promise<{ week: string; back: number }> {
  const api = await apiAs(role);
  try {
    for (let back = 9; back < 60; back++) {
      const week = shiftWeek(currentWeekKey(), -back);
      const r = await api.get(`/api/v1/hr/time/timesheets/${employeeId}?week=${week}`);
      const body = (await r.json()) as { status: string };
      if (body.status === "none") return { week, back };
    }
  } finally {
    await api.dispose();
  }
  throw new Error("No free week found in the last 60 weeks");
}

async function myEmployeeId(role: "employee" | "manager"): Promise<number> {
  const api = await apiAs(role);
  try {
    return ((await (await api.get("/api/v1/me")).json()) as { employee_id: number }).employee_id;
  } finally {
    await api.dispose();
  }
}

async function back(page: Page, weeks: number) {
  for (let i = 0; i < weeks; i++) await page.getByRole("button", { name: "Previous week" }).click();
}

test.describe("Module 1: time, leave and flexible work", () => {
  test("employee sends a week, the line manager approves it (FR-TIME)", async ({ page }) => {
    const { week, back: weeksBack } = await freeWeek("employee", await myEmployeeId("employee"));

    await signIn(page, "employee");
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "My time", exact: true }).click();
    await expect(page.getByRole("heading", { name: "My time" })).toBeVisible();
    await back(page, weeksBack);
    await expect(page.getByText(weekLabel(week))).toBeVisible();

    await page.getByRole("button", { name: "Add hours on Monday" }).click();
    await page.getByLabel("From", { exact: true }).fill("09:00");
    await page.getByLabel("To", { exact: true }).fill("17:30"); // "Go to a page" also contains "to"
    await page.getByRole("button", { name: "Add hours", exact: true }).click();
    await expect(page.getByText("8 h").first()).toBeVisible(); // 8.5 hours minus the 30-minute break
    await numberedShot(page, 31, "time-my-week");
    await page.getByRole("button", { name: /Send week for approval/ }).click();
    await expect(page.getByText("Waiting for your manager")).toBeVisible();
    await expect(page.getByRole("button", { name: /Add hours/ })).toHaveCount(0); // the week is locked
    await signOut(page);

    await signIn(page, "manager");
    await page.goto("/time/team");
    await back(page, weeksBack);
    // Scoped to the team list: the "Week approved" toast is a list item that names Ayla too.
    const row = page.getByRole("list", { name: /Timesheets of your team/ }).getByRole("listitem").filter({ hasText: "Ayla Demir" });
    await expect(row.getByText("Waiting for approval")).toBeVisible();
    await numberedShot(page, 32, "time-team");
    await page.getByRole("button", { name: "Approve Ayla Demir", exact: true }).click(); // exact: a pending leave request adds "Approve Ayla Demir's leave"
    await expect(row.getByText("Approved", { exact: true })).toBeVisible();
    await signOut(page);
  });

  test("a manager cannot decide their own week: no Approve button on their own row", async ({ page }) => {
    await signIn(page, "manager");
    await page.goto("/time/team");
    await expect(page.getByRole("list", { name: /Timesheets of your team/ })).toBeVisible();
    await expect(page.getByRole("listitem").filter({ hasText: "Mert Kaya" })).toHaveCount(0); // not even listed
  });

  test("HR adds a day to a balance with a reason; the employee sees it in the ledger", async ({ page }) => {
    const reason = `E2E goodwill day ${run}`;
    const aylaId = await myEmployeeId("employee");
    await signIn(page, "hr_admin");
    await page.goto("/hr/leave-admin");
    await page.getByLabel("Find person").fill("Ayla Demir");
    await page.getByLabel("Person", { exact: true }).selectOption(String(aylaId)); // the demo employee, by id
    await page.getByLabel("Days (+ or −)").fill("1");
    await expect(page.getByRole("button", { name: "Save adjustment" })).toBeDisabled(); // reason missing
    await page.getByLabel("Reason").fill(reason);
    await page.getByRole("button", { name: "Save adjustment" }).click();
    await expect(toast(page, "Balance adjusted")).toBeVisible();
    await signOut(page);

    await signIn(page, "employee");
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Leave", exact: true }).click();
    await expect(page.getByRole("list", { name: "Leave balances" })).toBeVisible();
    await expect(page.getByText(`HR adjustment: ${reason}`)).toBeVisible();
    await numberedShot(page, 33, "leave-ledger");
  });

  test("the week screen fits a phone without sideways scrolling (390 px)", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, "employee");
    await page.goto("/time");
    await expect(page.getByRole("heading", { name: "My time" })).toBeVisible();
    await expect(page.getByText("Not clocked in").or(page.getByText(/Clocked in since/))).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    await numberedShot(page, 34, "time-390");
  });
});
