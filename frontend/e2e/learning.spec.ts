import { expect, test, type Page } from "@playwright/test";
import { apiAs, numberedShot, refusal, signIn, toast } from "./helpers";

/**
 * Module 2 learning and development, end to end (MODULE2_PLAN.md 3.4). Written for the
 * live stack; run it with the servers up (see playwright.config.ts). Not run in the work
 * package that wrote it.
 *
 * Flow: the manager sets Ayla's Python level to 1. Ayla enrols in the Python course that
 * reaches level 3, the manager marks it passed, and the level shows as 3 on /growth.
 * Ayla also rates herself higher; that must not move the level. The gap and suggestion
 * part needs a career step (from the careers seed); it is skipped when none exists.
 */
const COURSE = "py-201"; // "Python for production services", reaches level 3
const COURSE_TITLE = "Python for production services";
const API = "/api/v1/talent/learning";

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

async function me(role: "employee" | "manager"): Promise<number> {
  const api = await apiAs(role);
  try {
    return ((await (await api.get("/api/v1/me")).json()) as { employee_id: number }).employee_id;
  } finally {
    await api.dispose();
  }
}

/** Start clean: no open enrolment in the course, and Ayla's Python level at 1. */
async function prepare(ayla: number) {
  const employee = await apiAs("employee");
  const manager = await apiAs("manager");
  try {
    const rows = (await (await employee.get(`${API}/enrolments`)).json()) as { id: number; course_key: string; status: string }[];
    for (const e of rows.filter((r) => r.course_key === COURSE && r.status === "enrolled")) {
      await employee.post(`${API}/enrolments/${e.id}/withdraw`, {});
    }
    const set = await manager.post(`${API}/assessments`, { employee_id: ayla, skill_key: "python", level: 1, source: "manager" });
    expect(set.ok()).toBeTruthy();
  } finally {
    await employee.dispose();
    await manager.dispose();
  }
}

test.describe("Module 2: learning and development", () => {
  test("employee enrols, manager completes it, the level rises on /growth", async ({ page }) => {
    const ayla = await me("employee");
    await prepare(ayla);

    // Ayla finds the course and enrols.
    await signIn(page, "employee");
    await page.goto("/learning");
    await expect(page.getByRole("heading", { name: "Learning", level: 1 })).toBeVisible();
    await page.getByLabel("Search courses").fill("production");
    // After an earlier run passed the course, the button reads "Enrol again in ...".
    await page.getByRole("button", { name: new RegExp(`^Enrol (again )?in ${COURSE_TITLE}$`) }).click();
    await expect(page.getByText("Enrolled", { exact: true }).first()).toBeVisible();

    // She rates herself at 5. That is stored but does not change the level others read.
    await page.goto("/learning/me");
    await page.getByRole("button", { name: /Rate a skill/ }).click();
    const rate = page.getByRole("dialog");
    await rate.getByLabel("Skill").selectOption({ label: "Python (Engineering)" });
    await rate.getByLabel("Level").selectOption("5");
    await rate.getByRole("button", { name: "Save my rating" }).click();
    await expect(toast(page, "Your rating is saved")).toBeVisible();
    const pythonRow = page.getByRole("row", { name: /^Python / }); // other skills also sit at level 1
    await expect(pythonRow.getByRole("img", { name: "Your own rating 5 of 5" })).toBeVisible();
    await expect(pythonRow.getByRole("img", { name: "Current level 1 of 5" })).toBeVisible();
    await numberedShot(page, 52, "learning-my-skills");

    // Gaps and suggestions need a career step; skip that part when none exists yet.
    const steps = page.getByLabel("Career step").locator("option");
    if ((await steps.count()) > 1) {
      await page.getByLabel("Career step").selectOption({ index: 1 });
      await expect(page.getByText(/skills for .* are met\./)).toBeVisible();
      await expect(page.getByRole("heading", { name: "Suggestions" })).toBeVisible();
    }
    await signOut(page);

    // The manager marks the course as passed.
    await signIn(page, "manager");
    await page.goto("/learning/team");
    await page.getByRole("button", { name: "Open Ayla Demir" }).click();
    const sheet = page.getByRole("dialog");
    await expect(sheet.getByText("Own rating 5 of 5")).toBeVisible();
    await sheet.getByRole("button", { name: `Mark ${COURSE_TITLE} as passed` }).click();
    // Other open enrolments keep their own "Passed" button, so read the status on this course's row.
    await expect(toast(page, "Marked as passed")).toBeVisible();
    const courseRow = sheet.getByRole("listitem").filter({ hasText: COURSE_TITLE });
    await expect(courseRow.getByRole("button", { name: `Mark ${COURSE_TITLE} as passed` })).toHaveCount(0);
    await expect(courseRow.getByText("Passed", { exact: true }).first()).toBeVisible(); // reruns keep earlier passes
    await numberedShot(page, 53, "learning-team");
    // The open sheet blocks the account menu. Escape would close the newer toast first, so use Close.
    await sheet.getByRole("button", { name: "Close" }).click();
    await expect(sheet).toHaveCount(0);
    await signOut(page);

    // Module 4 now reads level 3 for Python (the course reaches level 3).
    await signIn(page, "employee");
    await page.goto("/growth");
    const python = page.getByRole("listitem").filter({ hasText: /^Python$/ });
    await expect(python.getByRole("img", { name: "Level 3 of 5" })).toBeVisible();
  });

  test("a manager cannot complete their own enrolment, and an employee cannot open the team page", async ({ page }) => {
    const manager = await apiAs("manager");
    try {
      const mine = await manager.post(`${API}/enrolments`, { course_key: "sec-201" });
      if (mine.ok()) {
        const id = ((await mine.json()) as { items: { id: number }[] }).items[0]!.id;
        const own = await manager.post(`${API}/enrolments/${id}/complete`, { outcome: "pass" });
        expect(own.status()).toBe(403);
        await manager.post(`${API}/enrolments/${id}/withdraw`, {});
      }
    } finally {
      await manager.dispose();
    }
    await signIn(page, "employee");
    await page.goto("/learning/team");
    await expect(refusal(page)).toBeVisible();
    await expect(page.getByText("Skills the team lacks")).toHaveCount(0);
  });

  test("HR adds a course and records a certification that is about to expire", async ({ page }) => {
    const key = `e2e-${Date.now().toString(36)}`;
    await signIn(page, "hr_admin");
    await page.goto("/admin/courses");
    await page.getByRole("button", { name: /Add a course/ }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Key").fill(key);
    await dialog.getByLabel("Title").fill(`End to end course ${key}`);
    await dialog.getByLabel("Skill").selectOption({ label: "Python" });
    await dialog.getByRole("button", { name: "Add course" }).click();
    await expect(page.locator("main").getByText(`End to end course ${key}`)).toBeVisible(); // the toast repeats the title
    await numberedShot(page, 54, "learning-admin-courses");

    await page.goto("/learning/certifications");
    await page.getByRole("tab", { name: "Everyone" }).click();
    await expect(page.getByRole("heading", { name: "Certifications", level: 1 })).toBeVisible();
    await page.getByLabel("Status").selectOption("expiring");
    await expect(page.getByRole("table", { name: "Certifications" })).toBeVisible();
    await numberedShot(page, 55, "learning-certifications");
  });
});
