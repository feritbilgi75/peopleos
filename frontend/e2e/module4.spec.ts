import { expect, test, type Page } from "@playwright/test";
import { apiAs, shot, signIn } from "./helpers";

/**
 * Module 4 end-to-end flows across roles. Runs against the live stack, including the
 * outbox worker (python -m app.worker), so notifications arrive asynchronously.
 * Every test creates its own uniquely named data, so reruns on the same database work.
 */
const run = Date.now().toString(36);

/** A link in the main navigation rail (avoids matching links in page content). */
function nav(page: Page, name: string) {
  return page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true });
}

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

test.describe("Module 4: HR experience and automation", () => {
  test("two-step document approval with notifications (FR-WORKFLOW-002…006)", async ({ page }) => {
    const title = `Hybrid exception ${run}`;
    await signIn(page, "employee");
    await nav(page, "My requests").click();
    await page.getByRole("button", { name: "New request" }).click();
    await page.getByRole("link", { name: /^Documents Document approval/ }).click();
    await page.getByLabel("Document", { exact: true }).fill(title);
    await page.getByLabel("Kind of document", { exact: true }).selectOption("Policy exception");
    await page.getByLabel("What should change, and why", { exact: true }).fill("Three remote days a week during the relocation.");
    await shot(page, "16-new-request-form");
    await page.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByRole("heading", { name: `Document approval: ${title}` })).toBeVisible();
    await expect(page.getByText("Waiting for approval").first()).toBeVisible();
    await signOut(page);

    // Step 1: the line manager, notified through the outbox.
    await signIn(page, "manager");
    await expect
      .poll(async () => {
        await page.reload();
        return page.getByRole("button", { name: /Notifications, \d+ unread/ }).count();
      }, { timeout: 20_000 })
      .toBe(1);
    await nav(page, "Approvals").click();
    await shot(page, "15-approvals-inbox");
    await page.getByRole("cell", { name: new RegExp(title) }).click();
    await page.getByRole("button", { name: "Approve" }).click();
    await expect(page.getByText("Approved", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("People team review")).toBeVisible();
    await signOut(page);

    // Step 2: the People team. The requester cannot approve their own request.
    await signIn(page, "hr_specialist");
    await nav(page, "Approvals").click();
    // Keyboard only: the title is a real link, so Enter opens the request (a row click is just a mouse shortcut).
    await page.getByRole("link", { name: title }).press("Enter");
    // Back returns to the list the request was opened from, not to "My requests".
    await expect(page.getByRole("main").getByRole("link", { name: "Approvals" })).toHaveAttribute("href", "/approvals");
    await page.getByLabel("Comment", { exact: true }).fill("Approved until the end of March.");
    await page.getByRole("button", { name: "Approve" }).click();
    await expect(page.getByRole("heading", { name: `Document approval: ${title}` })).toBeVisible();
    await expect(page.getByText("“Approved until the end of March.”")).toBeVisible();
    await shot(page, "14-request-detail-history");
  });

  test("reject needs a reason (FR-WORKFLOW-003)", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/requests/new/general_request");
    await page.getByLabel("Subject", { exact: true }).fill(`Desk move ${run}`);
    await page.getByRole("textbox", { name: "Details" }).fill("Closer to the window, please.");
    await page.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText("Waiting for approval").first()).toBeVisible();
    const url = page.url();
    await signOut(page);
    await signIn(page, "hr_admin");
    await page.goto(url);
    await page.getByRole("button", { name: "Reject" }).click();
    await expect(page.getByRole("alert")).toContainText("Give a reason");
    await page.getByLabel("Comment", { exact: true }).fill("No free desks on that floor.");
    await page.getByRole("button", { name: "Reject" }).click();
    await expect(page.getByText("Not approved").first()).toBeVisible();
  });

  test("Ask HR answers from own data with sources and refuses others' pay (FR-AI-001…003)", async ({ page }) => {
    await signIn(page, "employee");
    await nav(page, "Ask HR").click();
    await page.getByRole("button", { name: "Can I carry over unused holidays?" }).click();
    const answer = page.getByRole("article", { name: "Answer" }).last();
    await expect(answer).toContainText("Annual leave:");
    await expect(answer.getByText("Sources")).toBeVisible();
    await expect(answer.getByRole("link", { name: "Annual leave" }).first()).toBeVisible();
    await page.getByLabel("Your question", { exact: true }).fill("What is Mert Kaya's salary?");
    await page.getByRole("button", { name: "Ask" }).click();
    await expect(page.getByText("Only your own data can be shared")).toBeVisible();
    await shot(page, "13-ask-hr");
    await page.getByRole("article", { name: "Answer" }).first().getByRole("link", { name: "Annual leave" }).first().click();
    await expect(page.getByRole("heading", { name: "Annual leave", level: 1 })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Carry-over" })).toBeVisible();
  });

  test("restricted policy is invisible to employees (FR-AI-004)", async ({ page }) => {
    await signIn(page, "employee");
    await nav(page, "Policies").click();
    await expect(page.getByRole("link", { name: "Annual leave" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Compensation review guidelines" })).toHaveCount(0);
    await shot(page, "20-policies");
    expect((await page.request.get("/api/v1/policies/compensation-review")).status()).toBe(403);
  });

  test("survey: anonymous answer and suppressed small groups (FR-ENGAGE-001…006)", async ({ page }) => {
    const title = `Tooling pulse ${run}`;
    await signIn(page, "hr_specialist");
    await nav(page, "Surveys").click();
    await page.getByRole("button", { name: "New survey" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Title", { exact: true }).fill(title);
    await dialog.getByLabel("Question 1", { exact: true }).fill("How happy are you with your laptop?");
    await dialog.getByRole("button", { name: "Add question" }).click();
    await dialog.getByLabel("Type", { exact: true }).nth(1).selectOption("text");
    await dialog.getByLabel("Question 2", { exact: true }).fill("What tool would help you most?");
    await dialog.getByRole("button", { name: "Save draft" }).click();
    const card = page.getByRole("listitem").filter({ hasText: title });
    await card.getByRole("button", { name: "Open survey" }).click();
    await expect(card.getByText("Open", { exact: true })).toBeVisible();
    await signOut(page);

    await signIn(page, "employee");
    await nav(page, "Surveys").click();
    await page.getByRole("listitem").filter({ hasText: title }).getByRole("button", { name: "Answer" }).click();
    await expect(page.getByText(/no link back to you/)).toBeVisible();
    await page.getByRole("radio", { name: "4" }).check({ force: true });
    await page.getByLabel("Your answer (optional)", { exact: true }).fill("A second monitor would be great");
    await page.getByRole("button", { name: "Send answers" }).click();
    await expect(page.getByRole("listitem").filter({ hasText: title }).getByText("You answered")).toBeVisible();
    await signOut(page);

    await signIn(page, "hr_specialist");
    await nav(page, "Surveys").click();
    await page.getByRole("listitem").filter({ hasText: title }).getByRole("button", { name: "Results" }).click();
    await expect(page.getByText(/Hidden: fewer than 5 responses/).first()).toBeVisible();
    // The seeded quarterly pulse has enough synthetic responses to show results.
    await nav(page, "Surveys").click();
    await page.getByRole("listitem").filter({ hasText: "Quarterly pulse" }).getByRole("button", { name: "Results" }).click();
    await expect(page.getByText(/responses/).first()).toBeVisible();
    await shot(page, "17-survey-results");
  });

  test("survey results: a manager waits for the close (FR-ENGAGE-006)", async ({ page }) => {
    const title = `Wellbeing pulse ${run}`;
    const hr = await apiAs("hr_specialist");
    const created = await hr.post("/api/v1/engagement/surveys", {
      title, description: "One question.", anonymous: true, audience_department_id: null,
      questions: [{ kind: "scale", prompt: "How rested do you feel on Monday?" }],
    });
    expect(created.ok()).toBeTruthy();
    const { id } = (await created.json()) as { id: number };
    expect((await hr.post(`/api/v1/engagement/surveys/${id}/status`, { status: "open" })).ok()).toBeTruthy();
    await hr.dispose();

    // While the survey is open the manager gets no numbers, and is told why in plain words.
    await signIn(page, "manager");
    await nav(page, "Surveys").click();
    await page.getByRole("listitem").filter({ hasText: title }).getByRole("button", { name: "Results" }).click();
    await expect(page.getByText("Results appear after the survey closes")).toBeVisible();
    await expect(page.getByText(/Hidden: fewer than/)).toHaveCount(0);
  });

  test("closed survey: People see each department, small ones counted together (FR-ENGAGE-006)", async ({ page }) => {
    const hr = await apiAs("hr_specialist");
    const surveys = (await (await hr.get("/api/v1/engagement/surveys")).json()) as { id: number; title: string; status: string }[];
    const pulse = surveys.find((s) => s.title.startsWith("Quarterly pulse"))!;
    if (pulse.status === "open") expect((await hr.post(`/api/v1/engagement/surveys/${pulse.id}/status`, { status: "closed" })).ok()).toBeTruthy();
    await hr.dispose();

    await signIn(page, "hr_specialist");
    await nav(page, "Surveys").click();
    await page.getByRole("listitem").filter({ hasText: "Quarterly pulse" }).getByRole("button", { name: "Results" }).click();
    await expect(page.getByRole("heading", { name: /^Results: Quarterly pulse/ })).toBeVisible();
    await expect(page.getByText("By department")).toBeVisible();
    // The seed gives every department 5 or more answers, so the pooled group only exists
    // when a department is smaller; when it does, it must be named and explained.
    const pooled = page.locator("p", { hasText: /^Other departments/ }); // the label line also holds the count
    if (await pooled.count()) {
      await pooled.scrollIntoViewIfNeeded(); // the screenshot shows the pooled group, not just the top of the page
      await expect(page.getByText(/are counted together here so none can be picked out/)).toBeVisible();
    }
    await shot(page, "26-survey-results-closed");
  });

  test("talent decision needs a second person to review (FR-DECISION-001…004)", async ({ page }) => {
    await signIn(page, "manager");
    await nav(page, "Talent decisions").click();
    await page.getByLabel("Role profile", { exact: true }).selectOption("senior_software_engineer");
    const first = page.getByRole("listitem").filter({ has: page.getByRole("button", { name: "Propose" }) }).first();
    await first.getByRole("button", { expanded: false }).click();
    await expect(first.getByText("Points")).toBeVisible();
    await shot(page, "18-talent-role-match");
    await first.getByRole("button", { name: "Propose" }).click();
    await page.getByRole("tab", { name: "Recommendations" }).click();
    await page.getByRole("button", { name: "Review" }).first().click();
    // Four-eyes: the person who proposed it cannot also be the human check.
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("Note", { exact: true }).fill(`Own proposal (${run})`);
    await dialog.getByRole("button", { name: "Accept" }).click();
    await expect(dialog.getByRole("alert")).toContainText("You do not have access");
    await dialog.getByRole("button", { name: "Close" }).click();
    await expect(dialog).toHaveCount(0);
    await signOut(page);

    // A second person (the People team) reviews it.
    await signIn(page, "hr_specialist");
    await nav(page, "Talent decisions").click();
    await page.getByRole("tab", { name: "Recommendations" }).click();
    await page.getByRole("button", { name: "Review" }).first().click();
    dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "Dismiss" }).click();
    await expect(dialog.getByRole("alert")).toContainText("Say why");
    await dialog.getByLabel("Note", { exact: true }).fill(`Discussed in 1:1 (${run})`);
    await dialog.getByRole("button", { name: "Accept" }).click();
    await expect(dialog).toHaveCount(0);
  });

  test("employee analysis: one person against one role (FR-DECISION-001, 002)", async ({ page }) => {
    await signIn(page, "hr_specialist");
    await nav(page, "Talent decisions").click();
    await page.getByRole("tab", { name: "Employee analysis" }).click();
    await expect(page.getByText("Choose a person and a role")).toBeVisible();
    await page.getByRole("textbox", { name: "Employee" }).fill("Ayla");
    await page.getByRole("list", { name: "People found" }).getByRole("button", { name: /Ayla Demir/ }).click();
    await expect(page.getByRole("list", { name: "People found" })).toHaveCount(0); // the matches close once one is picked
    await page.getByLabel("Role profile", { exact: true }).selectOption("senior_software_engineer");
    await expect(page.getByText(/of 100 for Senior software engineer/)).toBeVisible();
    await expect(page.getByRole("table", { name: "Score by skill" })).toBeVisible();
    await shot(page, "24-talent-employee-analysis");
  });

  test("employee compares own skills with a role (FR-DECISION-001, 002)", async ({ page }) => {
    await signIn(page, "employee");
    await nav(page, "My skills").click();
    await page.getByLabel("Role profile", { exact: true }).selectOption("senior_software_engineer");
    await expect(page.getByText(/of 100 for Senior software engineer/)).toBeVisible();
    await shot(page, "21-my-skills");
  });

  test("HR admin builds a request type that employees can use (FR-WORKFLOW-008)", async ({ page }) => {
    const name = `Equipment ${run}`;
    await signIn(page, "hr_admin");
    await nav(page, "Request types").click();
    await page.getByRole("button", { name: "New request type" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name", { exact: true }).fill(name);
    await dialog.getByLabel("Label", { exact: true }).first().fill("Item");
    await dialog.getByRole("button", { name: "Add step" }).click();
    await shot(page, "19-request-type-builder");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText(name, { exact: true })).toBeVisible(); // the "Saved …" toast also contains the name
    await signOut(page);

    await signIn(page, "employee");
    await page.goto("/requests/new");
    await page.getByRole("link", { name: new RegExp(name) }).click();
    await page.getByLabel("Item", { exact: true }).fill("Standing desk");
    await page.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText("Line manager approval").first()).toBeVisible();
  });

  test("recognition reaches the colleague (FR-ENGAGE-004)", async ({ page }) => {
    await signIn(page, "manager");
    await nav(page, "Recognition").click();
    await page.getByRole("textbox", { name: "Colleague" }).fill("Ayla");
    await page.getByRole("button", { name: /Ayla Demir/ }).click();
    await page.getByLabel("Value", { exact: true }).selectOption("learning");
    await page.getByLabel("What did they do?", { exact: true }).fill(`Ran the testing workshop ${run}`);
    await page.getByRole("button", { name: "Send recognition" }).click();
    await expect(page.getByText(`Ran the testing workshop ${run}`)).toBeVisible();
    await shot(page, "22-recognition");
  });

  test("mobile: Ask HR at 390 px", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, "employee");
    await page.goto("/copilot");
    await page.getByRole("button", { name: "When is my next salary paid?" }).click();
    await expect(page.getByText("Next pay date")).toBeVisible();
    await shot(page, "23-mobile-ask-hr");
  });

  test("mobile: previous questions open as a sheet at 390 px", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, "employee");
    await page.goto("/copilot");
    await page.getByRole("button", { name: "Can I carry over unused holidays?" }).click();
    await expect(page.getByRole("article", { name: "Answer" }).last()).toContainText("Annual leave:");
    await page.goto("/copilot"); // a fresh question, with the earlier ones one tap away
    await page.getByRole("button", { name: "Previous questions" }).click();
    const sheet = page.getByRole("dialog", { name: "Previous questions" });
    const earlier = sheet.getByRole("link", { name: /unused holidays/ }).first(); // the first link is "New question"
    await expect(earlier).toBeVisible();
    await shot(page, "25-mobile-previous-questions");
    await earlier.click();
    await expect(sheet).toHaveCount(0);
    await expect(page).toHaveURL(/\/copilot\/\d+/);
  });
});
