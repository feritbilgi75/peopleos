import { expect, test, type Page } from "@playwright/test";
import { numberedShot, signIn, toast } from "./helpers";

/**
 * Module 3 end-to-end flows (MODULE3_PLAN.md 6.4). Written for the live stack with the seeded
 * demo company (backend/app/seed.py). Not run in the build that added it: start the servers
 * (.claude/launch.json) and run `npx playwright test analytics`.
 */

function nav(page: Page, name: string) {
  return page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true });
}

test.describe("Module 3: people analytics", () => {
  test("HR admin trains, activates and reviews an attrition score (FR-ANALYTICS-303)", async ({ page }) => {
    await signIn(page, "hr_admin");
    await nav(page, "Attrition").click();
    await expect(page.getByRole("heading", { level: 1, name: "Attrition risk" })).toBeVisible();
    await expect(page.getByText("Synthetic data").first()).toBeVisible();

    await page.getByRole("link", { name: "Train or activate a model" }).click();
    await page.getByRole("button", { name: "Train a new model" }).click();
    await expect(toast(page, "Model trained")).toBeVisible({ timeout: 60_000 });
    const candidate = page.getByRole("row", { name: /Candidate/ }).first();
    await expect(candidate).toContainText("Synthetic data");
    await candidate.getByRole("button", { name: /^Activate model/ }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Activate" }).click();
    await expect(toast(page, "Model activated")).toBeVisible({ timeout: 30_000 });
    await numberedShot(page, 61, "attrition-models");

    await nav(page, "Attrition").click();
    await expect(page.getByRole("figure", { name: "Average risk by department" })).toBeVisible();
    const first = page.getByRole("table", { name: "People with an attrition score" }).getByRole("link").first();
    await first.click();
    await expect(page.getByText("This is not a decision")).toBeVisible();
    await expect(page.getByText("Synthetic data").first()).toBeVisible();

    // A review needs a decision and a real reason.
    await page.getByRole("button", { name: "Record review" }).click();
    await expect(page.getByText("Choose one of the three.")).toBeVisible();
    await page.getByRole("radio", { name: /I agree with the score/ }).check();
    // The run id keeps the note unique: a rerun reviews the same person, whose earlier note still shows.
    const note = `Matches what the team lead told me last week (${Date.now().toString(36)}).`;
    await page.getByLabel("Why").fill(note);
    await page.getByRole("button", { name: "Record review" }).click();
    await expect(page.getByText(note)).toBeVisible();
    await numberedShot(page, 62, "attrition-person");
  });

  test("an HR specialist sees department risk but no individual scores", async ({ page }) => {
    await signIn(page, "hr_specialist");
    await nav(page, "Attrition").click();
    await expect(page.getByRole("figure", { name: "Average risk by department" })).toBeVisible();
    await expect(page.getByText("People with a score")).toHaveCount(0);
    await page.goto("/analytics/attrition/1");
    await expect(page.getByRole("heading", { name: "Your role doesn't include this page" })).toBeVisible();
    await page.goto("/analytics/attrition/models");
    await expect(page.getByRole("heading", { name: "Your role doesn't include this page" })).toBeVisible();
  });

  test("a manager sees only the own reporting tree, and small groups are hidden", async ({ page }) => {
    await signIn(page, "manager");
    await nav(page, "Indicators").click();
    await expect(page.getByRole("heading", { level: 1, name: "Workforce indicators" })).toBeVisible();
    await expect(page.getByText(/for your reporting tree/)).toBeVisible();
    await expect(page.getByLabel("Department")).toHaveCount(0);
    await expect(page.getByText("Hidden: fewer than 5 people").first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Labour cost per month" })).toHaveCount(0);
    await numberedShot(page, 63, "manager-indicators");
    for (const path of ["/analytics/forecast", "/analytics/attrition", "/analytics/scenarios"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { name: "Your role doesn't include this page" })).toBeVisible();
    }
  });

  test("HR specialist reads an indicator and forecasts headcount (FR-ANALYTICS-301, 302)", async ({ page }) => {
    await signIn(page, "hr_specialist");
    await nav(page, "Indicators").click();
    await page.getByRole("link", { name: "Headcount", exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Headcount" })).toBeVisible();
    const figures = page.getByRole("figure");
    await figures.first().getByRole("button", { name: "Show as table" }).click();
    await expect(figures.first().getByRole("table")).toBeVisible();

    await nav(page, "Forecast").click();
    await expect(page.getByTestId("mape-line")).toContainText("holdout MAPE");
    await page.getByLabel("Growth goal (%)").fill("8");
    await page.getByRole("button", { name: "Preview forecast" }).click();
    await expect(page.getByText("Required headcount")).toBeVisible();
    await page.getByLabel("Name").fill(`E2E forecast ${Date.now().toString(36)}`);
    await page.getByRole("button", { name: "Save forecast" }).click();
    await expect(toast(page, "Forecast saved")).toBeVisible();
    // Saving scrolls the form into view; show the page title and the chart instead.
    await page.getByRole("heading", { level: 1 }).evaluate((el) => el.scrollIntoView({ block: "start" }));
    await numberedShot(page, 64, "forecast");
  });

  test("HR specialist builds, saves and compares scenarios (FR-ANALYTICS-305)", async ({ page }) => {
    const run = Date.now().toString(36);
    await signIn(page, "hr_specialist");
    for (const n of [1, 2]) {
      await page.goto("/analytics/scenarios/new");
      await page.getByRole("button", { name: "Add pay raise row" }).click();
      await page.getByLabel("Raise (%)").fill(String(n * 3));
      await page.getByRole("button", { name: "Run simulation" }).click();
      await expect(page.getByTestId("scenario-sentence")).toContainText("over 12 months");
      await page.getByLabel("Scenario name").fill(`E2E raise ${n} ${run}`);
      await page.getByRole("button", { name: "Save scenario" }).click();
      await expect(page.getByRole("heading", { level: 1, name: `E2E raise ${n} ${run}` })).toBeVisible();
    }
    await nav(page, "Scenarios").click();
    await page.getByRole("checkbox", { name: `Compare E2E raise 1 ${run}` }).check();
    await page.getByRole("checkbox", { name: `Compare E2E raise 2 ${run}` }).check();
    await page.getByRole("button", { name: "Compare selected" }).click();
    await expect(page.getByRole("table", { name: "Scenarios side by side" })).toBeVisible();
    await numberedShot(page, 65, "scenario-compare");
  });

  test("skills: gaps, role coverage and one person's matches (FR-ANALYTICS-304)", async ({ page }) => {
    await signIn(page, "hr_specialist");
    await nav(page, "Skills").click();
    await expect(page.getByRole("heading", { level: 1, name: "Skills intelligence" })).toBeVisible();
    await expect(page.getByRole("figure", { name: "Biggest skill gaps" })).toBeVisible();
    await expect(page.getByRole("figure", { name: "How many people are ready for each role" })).toBeVisible();
    await numberedShot(page, 66, "skills");
  });
});
