import { expect, test, type Page } from "@playwright/test";
import { apiAs, numberedShot, refusal, signIn } from "./helpers";

/**
 * Module 2 careers and succession, end to end (MODULE2_PLAN.md 3.5). Written for the live
 * stack; run it with the servers up (see playwright.config.ts). Not run in the work package
 * that wrote it.
 *
 * Flow: HR defines a career path. Ayla sets one of its steps as her target. Mert nominates a
 * report as high potential, and a different HR user confirms it. HR marks a position as
 * critical and adds a successor. The nomination and succession parts need seeded ratings and
 * positions; each skips with a note when the demo data cannot supply them.
 */
const RUN = Date.now().toString(36);
const PATH_KEY = `e2e-${RUN}`;
const PATH_NAME = `E2E track ${RUN}`;
const STEP_ONE = `E2E starter ${RUN}`;
const STEP_TWO = `E2E senior ${RUN}`;

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

test.describe("Module 2: careers and succession", () => {
  test("HR defines a path, an employee aims for a step, a nomination is confirmed, a successor is named", async ({ page }) => {
    // Five sign-ins and a long run of steps: 23-28 s locally, 31.5 s on the CI runner (limit 30 s).
    // The CI trace shows the whole flow ran, one second per step, so this is time, not a stall.
    test.slow();
    // 1. HR defines a path with two steps.
    await signIn(page, "hr_specialist");
    await page.goto("/careers");
    await expect(page.getByRole("heading", { name: "Careers", level: 1 })).toBeVisible();
    await page.getByRole("tab", { name: "Manage paths" }).click();
    await page.getByRole("button", { name: "New path" }).click();
    const form = page.getByRole("dialog");
    await form.getByLabel("Key").fill(PATH_KEY);
    await form.getByLabel("Name").fill(PATH_NAME);
    await form.getByLabel("Step 1 title").fill(STEP_ONE);
    await form.getByRole("button", { name: "Add a skill" }).first().click();
    await form.getByLabel("Step 1 skill 1").selectOption({ label: "Python" });
    await form.getByRole("button", { name: "Add a step" }).click();
    await form.getByLabel("Step 2 title").fill(STEP_TWO);
    await form.getByRole("button", { name: "Add a skill" }).last().click();
    await form.getByLabel("Step 2 skill 1").selectOption({ label: "Python" });
    await form.getByLabel("Level needed").last().selectOption("5");
    await form.getByRole("button", { name: "Create path" }).click();
    await expect(page.getByText("Path created", { exact: true })).toBeVisible();
    await expect(page.getByText(PATH_NAME)).toBeVisible();
    await numberedShot(page, 56, "careers-manage-paths");
    await signOut(page);

    // 2. Ayla sets the second step as her target and sees her readiness as a number.
    await signIn(page, "employee");
    await page.goto("/careers");
    await page.getByRole("button", { name: `Set as my target: ${STEP_TWO}` }).click();
    await expect(page.getByText("Target step saved", { exact: true })).toBeVisible();
    const target = page.getByRole("region", { name: "Your target step" });
    await expect(target.getByText(STEP_TWO)).toBeVisible();
    await expect(target.getByRole("meter")).toBeVisible();
    await expect(target.getByText(/required skills met/)).toBeVisible();
    await numberedShot(page, 57, "careers-my-target");

    // An employee has no route to potential or succession screens.
    await page.goto("/careers/potential");
    await expect(refusal(page)).toBeVisible();
    await signOut(page);

    // 3. Mert nominates a report. The list shows every criterion with its value.
    await signIn(page, "manager");
    await page.goto("/careers/potential");
    await expect(page.getByRole("heading", { name: "High potential", level: 1 })).toBeVisible();
    await page.getByLabel(/Also show people who meet fewer than two criteria/).check();
    const nominate = page.getByRole("button", { name: /^Nominate / }).first();
    let nominated = false;
    // Wait for the list (isVisible does not wait, so the step used to be skipped while it loaded).
    await expect(page.getByText(/of 3 criteria met/).first().or(page.getByText("No one to show"))).toBeVisible();
    if ((await nominate.count()) > 0) {
      await expect(page.getByText(/criteria met/).first()).toBeVisible();
      await nominate.click();
      const box = page.getByRole("dialog");
      await box.getByLabel("Reason").fill("Leads hard releases and teaches colleagues along the way.");
      await box.getByRole("button", { name: "Send nomination" }).click();
      await expect(page.getByText("Nomination sent to HR", { exact: true })).toBeVisible();
      nominated = true;
      await numberedShot(page, 58, "careers-potential");
    } else {
      test.info().annotations.push({ type: "note", description: "No report without an open nomination: nomination step skipped." });
    }
    await signOut(page);

    // 4. A different HR user confirms it. The nominator could not.
    if (nominated) {
      await signIn(page, "hr_admin");
      await page.goto("/careers/potential");
      await page.getByRole("tab", { name: "Nominations" }).click();
      await page.getByRole("button", { name: /^Confirm / }).first().click();
      const decide = page.getByRole("dialog");
      await decide.getByRole("button", { name: "Confirm high potential" }).click();
      await expect(decide.getByText("Write a reason of at least 10 characters.")).toBeVisible(); // the reason is required
      await decide.getByLabel("Reason for your decision").fill("Read the rule reasons and agreed with the line manager.");
      await decide.getByRole("button", { name: "Confirm high potential" }).click();
      await expect(page.getByText("High potential confirmed", { exact: true })).toBeVisible();
      await signOut(page);
    }

    // 5. HR marks a position as critical and adds a successor.
    await signIn(page, "hr_specialist");
    await page.goto("/careers/succession");
    await expect(page.getByRole("heading", { name: "Succession", level: 1 })).toBeVisible();
    await page.getByRole("button", { name: "Mark a position as critical" }).first().click();
    const mark = page.getByRole("dialog");
    const options = mark.getByLabel("Position").locator("option");
    if ((await options.count()) > 1) {
      await mark.getByLabel("Position").selectOption({ index: 1 });
      await mark.getByLabel("Why is it critical?").fill(`The post cannot stay empty for long (${RUN}).`);
      await mark.getByRole("button", { name: "Mark as critical" }).click();
      await expect(page.getByText("Marked as critical", { exact: true })).toBeVisible();
      await page.getByRole("button", { name: /^Create plan for / }).last().click();
      const plan = page.getByRole("dialog");
      await plan.getByLabel("Search for a successor").fill("a");
      const choices = plan.getByLabel("Add a successor").locator("option");
      await expect.poll(async () => choices.count()).toBeGreaterThan(1);
      await plan.getByLabel("Add a successor").selectOption({ index: 1 });
      await expect(plan.getByText(/Successors, best first \(1 of 5\)/)).toBeVisible();
      await plan.getByRole("button", { name: "Save plan" }).click();
      await expect(page.getByText("Succession plan saved", { exact: true })).toBeVisible();
      await numberedShot(page, 59, "careers-succession");
    } else {
      test.info().annotations.push({ type: "note", description: "No active position left to mark: succession step skipped." });
      await mark.getByRole("button", { name: "Cancel" }).click();
    }

    // The same screens work on a phone. The tables scroll, nothing overlaps.
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/careers/succession");
    await expect(page.getByRole("heading", { name: "Succession", level: 1 })).toBeVisible();
    await numberedShot(page, 60, "careers-succession-390");
    const api = await apiAs("hr_specialist");
    try {
      expect((await api.get("/api/v1/talent/career/paths")).ok()).toBeTruthy();
    } finally {
      await api.dispose();
    }
  });
});
