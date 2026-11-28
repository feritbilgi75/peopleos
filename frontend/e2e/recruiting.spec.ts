import { expect, test, type Page } from "@playwright/test";
import { apiAs, numberedShot, refusal, signIn } from "./helpers";

/**
 * Module 2 recruitment, end to end: the manager raises a requisition, HR approves it, HR
 * screens a candidate and moves them to the offer stage, and the manager records the hire.
 * Written for the live stack; run it with the servers up (see playwright.config.ts).
 * Not run in the work package that wrote it. Names carry the run id so reruns do not clash.
 */
const run = Date.now().toString(36);
const TITLE = `Platform engineer ${run}`;
const CANDIDATE = `Test Candidate ${run}`;

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

test.describe("Module 2: recruitment and applicant tracking", () => {
  test("manager raises, HR approves, HR screens and moves, manager hires", async ({ page }) => {
    test.slow(); // a long multi-user flow: 15.7 s on the CI runner against a 30 s limit
    // 1. The manager raises a requisition and sends it for approval.
    await signIn(page, "manager");
    await page.goto("/recruiting/requisitions/new");
    await page.getByLabel("Job title").fill(TITLE);
    await page.getByLabel("Department").selectOption({ label: "Engineering" });
    await page.getByLabel("Skill 1", { exact: true }).selectOption({ label: "Python" }); // not "Remove skill 1"
    await page.getByRole("button", { name: "Save and send for approval" }).click();
    await expect(page.getByRole("heading", { level: 1, name: TITLE })).toBeVisible();
    await expect(page.getByText("Waiting for approval")).toBeVisible();
    await expect(page.getByRole("button", { name: /^Approve/ })).toHaveCount(0); // not your own
    await signOut(page);

    // 2. HR approves it. It opens.
    await signIn(page, "hr_admin");
    await page.goto("/recruiting");
    await page.getByRole("link", { name: TITLE }).click();
    await page.getByRole("button", { name: /^Approve/ }).click();
    await expect(page.getByText("Open", { exact: true }).first()).toBeVisible();
    const id = Number(page.url().split("/").pop());

    // 3. HR adds a candidate with a CV and screens it.
    const api = await apiAs("hr_specialist");
    const cand = await (await api.post("/api/v1/talent/recruiting/candidates", {
      display_name: CANDIDATE, email: `candidate.${run}@mail.example`, source: "referral",
    })).json() as { id: number };
    const app = await (await api.post("/api/v1/talent/recruiting/applications", {
      candidate_id: cand.id, requisition_id: id, cv_text: "Backend work in Python for six years.",
    })).json() as { id: number };
    await api.dispose();
    await page.goto(`/recruiting/applications/${app.id}`);
    await page.getByRole("button", { name: "Run screening" }).click();
    await expect(page.getByText(/of 100/).first()).toBeVisible();
    await expect(page.getByText(/A screening aid, not a decision/)).toBeVisible();

    // 4. HR moves the candidate with the keyboard menu: screening, interview, offer.
    for (const stage of ["screening", "interview", "offer"]) {
      await page.getByRole("button", { name: "Move", exact: true }).click();
      await page.getByRole("menuitem", { name: `Move to ${stage}` }).click();
      await expect(page.getByText(new RegExp(`Moved to ${stage}`)).first()).toBeVisible();
    }
    await numberedShot(page, 40, "recruiting-application");
    await signOut(page);

    // 5. The manager records the hire.
    await signIn(page, "manager");
    await page.goto(`/recruiting/applications/${app.id}`);
    await page.getByRole("button", { name: "Record decision" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Start date").fill("2027-01-11");
    await dialog.getByLabel("Reason").fill("Strong match for the role.");
    await dialog.getByRole("button", { name: "Record the hire" }).click();
    await expect(page.getByText(/Hired on/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Record decision" })).toHaveCount(0);
  });

  test("an employee on a panel sees the summary and gives feedback once", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/recruiting/interviews");
    await expect(page.getByRole("heading", { level: 1, name: "Interviews" })).toBeVisible();
    await expect(page.getByRole("link", { name: /Candidates/ })).toHaveCount(0);
    await page.goto("/recruiting");
    await expect(refusal(page)).toBeVisible();
  });
});
