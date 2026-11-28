import { expect, test, type Locator, type Page } from "@playwright/test";
import { apiAs, numberedShot, signIn, toast } from "./helpers";

/**
 * Module 2 performance, end to end: HR opens a review cycle and moves it through every
 * phase, the employee sets goals and writes a self review, the manager writes the review,
 * HR calibrates and releases, and the employee reads the result. Written for the live
 * stack; run it with the servers up (see playwright.config.ts). Not run in the work package
 * that wrote it. The steps share one cycle, so they run in order. Names carry the run id.
 */
const run = Date.now().toString(36);
const cycleName = `E2E review ${run}`;
const objective = `Ship the onboarding revamp ${run}`;
const keyResult = `Run guided demos ${run}`;
const BASE = "/api/v1/talent/performance";
const COMPETENCIES = ["Delivery", "Collaboration", "Ownership", "Communication", "Growth"];

let cycleId = 0;

test.describe.configure({ mode: "serial" });

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

/** The id of the cycle this run created, read through the API (the flow under test is still the UI). */
async function findCycleId(): Promise<number> {
  const api = await apiAs("hr_admin");
  try {
    const cycles = (await (await api.get(`${BASE}/cycles`)).json()) as { id: number; name: string }[];
    const found = cycles.find((c) => c.name === cycleName);
    if (!found) throw new Error(`Cycle "${cycleName}" was not created`);
    return found.id;
  } finally {
    await api.dispose();
  }
}

/** The row of the cycle list that belongs to this run's cycle. */
const cycleRow = (page: Page) =>
  page.getByRole("list", { name: "Review cycles" }).getByRole("listitem").filter({ hasText: cycleName });

/** Clicks the next-step button of the cycle, confirms, and waits for the new phase to show. */
async function moveCycle(page: Page, step: string, phase: string) {
  const row = cycleRow(page);
  await row.getByRole("button", { name: new RegExp(`^${step}`) }).click();
  await page.getByRole("dialog").getByRole("button", { name: step, exact: true }).click();
  await expect(row.getByText(phase, { exact: true })).toBeVisible();
}

/** Radio buttons are visually hidden, so they are checked directly. */
async function rate(scope: Locator | Page, group: string, value: number, label: string) {
  await scope.getByRole("radio", { name: `${group}: ${value}, ${label}`, exact: true }).check({ force: true });
}

async function rateAll(scope: Locator | Page) {
  for (const c of COMPETENCIES) await rate(scope, c, 3, "Meets expectations");
  await rate(scope, "Overall rating", 3, "Meets expectations");
}

test.describe("Module 2: performance cycle", () => {
  test("HR opens a new review cycle for goal setting", async ({ page }) => {
    await signIn(page, "hr_admin");
    await page.goto("/admin/review-cycles");
    await expect(page.getByRole("heading", { name: "Review cycles", level: 1 })).toBeVisible();

    await page.getByRole("button", { name: "New cycle" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByRole("button", { name: "Create cycle" })).toBeDisabled(); // nothing filled in yet
    await dialog.getByLabel("Name").fill(cycleName);
    await dialog.getByLabel("Period starts").fill("2030-01-01");
    await dialog.getByLabel("Period ends").fill("2030-12-31");
    await dialog.getByLabel("Self reviews due").fill("2030-12-10");
    await dialog.getByLabel("Manager reviews due").fill("2030-12-20");
    await dialog.getByRole("button", { name: "Create cycle" }).click();
    await expect(toast(page, "Cycle created")).toBeVisible();

    const row = cycleRow(page);
    await expect(row.getByText("Draft", { exact: true })).toBeVisible();
    await expect(row.getByText("HR has not opened this cycle yet.")).toBeVisible();
    await moveCycle(page, "Open for goal setting", "Setting goals");
    await numberedShot(page, 44, "review-cycles-admin");
    cycleId = await findCycleId();
    await signOut(page);
  });

  test("the employee adds goals, checks in and asks for 360 feedback", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto(`/performance?cycle=${cycleId}`);
    await expect(page.getByRole("heading", { name: "Goals and reviews", level: 1 })).toBeVisible();
    await expect(page.getByLabel("Review cycle")).toHaveValue(String(cycleId));
    await expect(page.getByText("No goals yet")).toBeVisible();

    // An objective first: a key result needs a parent.
    await page.getByRole("button", { name: "Add goal" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("Type").selectOption("objective");
    await dialog.getByLabel("Title").fill(objective);
    await dialog.getByRole("button", { name: "Save goal" }).click();
    await expect(toast(page, "Goal added")).toBeVisible();

    await page.getByRole("button", { name: "Add goal" }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Type").selectOption("key_result");
    await dialog.getByLabel("Title").fill(keyResult);
    await dialog.getByLabel("Parent objective").selectOption({ index: 1 }); // the objective just added
    await dialog.getByLabel("Target").fill("10");
    await dialog.getByRole("button", { name: "Save goal" }).click();
    await expect(page.getByRole("list", { name: "Goal tree" }).getByText(keyResult)).toBeVisible(); // the toast repeats the title

    await page.getByRole("button", { name: `Check in on ${keyResult}` }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("New value").fill("4");
    await dialog.getByRole("button", { name: "Save check-in" }).click();
    await expect(toast(page, "Check-in saved")).toBeVisible();
    await expect(page.getByText("40%").first()).toBeVisible(); // 4 of 10 from 0
    await numberedShot(page, 45, "goals");

    // 360 feedback: three people, who answer anonymously.
    await page.goto("/performance/feedback?tab=requests");
    await page.getByRole("button", { name: "Ask for 360 feedback" }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Review cycle").selectOption({ label: cycleName });
    const send = dialog.getByRole("button", { name: "Send requests" });
    await expect(send).toBeDisabled(); // fewer than three people
    const addable = dialog.getByRole("list", { name: "People found" }).getByRole("button", { name: /^Add /, disabled: false });
    await expect(addable.first()).toBeVisible();
    for (let i = 0; i < 3; i++) await addable.first().click();
    await expect(dialog.getByText(/3 chosen/)).toBeVisible();
    await expect(send).toBeEnabled();
    await send.click();
    await expect(toast(page, "Requests sent")).toBeVisible();
    const sent = page.getByRole("list", { name: "Feedback you asked for" }).getByRole("listitem").filter({ hasText: cycleName });
    await expect(sent.getByText(/^Asked: /)).toBeVisible();
    await expect(sent.getByText("Results appear once at least 3 people answer")).toBeVisible(); // no count yet
    await expect(page.getByText(/answered by/i)).toHaveCount(0);
    await numberedShot(page, 46, "feedback-requests");
    await signOut(page);
  });

  test("HR opens self reviews and the employee submits one", async ({ page }) => {
    await signIn(page, "hr_admin");
    await page.goto("/admin/review-cycles");
    await moveCycle(page, "Open self reviews", "Self reviews open");
    await signOut(page);

    await signIn(page, "employee");
    await page.goto(`/performance/reviews/${cycleId}`);
    await expect(page.getByText("Write your self review. Goals and check-ins stay open.")).toBeVisible();
    const form = page.getByRole("form", { name: "Your self review" });
    await rateAll(form);
    await form.getByLabel("Comments").fill(`Shipped the revamp and ran the first demos. ${run}`);
    await form.getByRole("button", { name: "Submit review" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Submit review" }).click(); // sending asks first
    await expect(toast(page, "Review submitted")).toBeVisible();
    await expect(page.getByText("Waiting for your manager")).toBeVisible();
    await numberedShot(page, 47, "self-review");
    await signOut(page);
  });

  test("HR opens manager reviews and the manager writes one", async ({ page }) => {
    await signIn(page, "hr_admin");
    await page.goto("/admin/review-cycles");
    await moveCycle(page, "Open manager reviews", "Manager reviews open");
    await signOut(page);

    await signIn(page, "manager");
    await page.goto("/performance/team");
    await page.getByLabel("Review cycle", { exact: true }).selectOption({ label: cycleName }); // not the "Review cycles" list
    const team = page.getByRole("list", { name: "Reviews of your team" });
    const ayla = team.getByRole("listitem").filter({ hasText: "Ayla Demir" });
    await expect(ayla.getByText("Submitted").first()).toBeVisible(); // her self review
    await numberedShot(page, 48, "team-reviews");
    await ayla.getByRole("link", { name: "Review Ayla Demir" }).click();

    await expect(page.getByRole("heading", { name: "Ayla Demir", level: 1 })).toBeVisible();
    const form = page.getByRole("form", { name: "Manager review" });
    await rateAll(form);
    await form.getByLabel("Comments").fill(`Solid delivery, clear plans. ${run}`);
    await form.getByRole("button", { name: "Submit review" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Submit review" }).click();
    await expect(toast(page, "Review submitted")).toBeVisible();
    await signOut(page);
  });

  test("HR calibrates, then releases the results after a clear warning", async ({ page }) => {
    await signIn(page, "hr_admin");
    await page.goto("/admin/review-cycles");
    await moveCycle(page, "Start calibration", "Calibration");

    // The overview lists the people of the cycle, with a way into each review.
    await page.getByLabel("Review cycle", { exact: true }).selectOption({ label: cycleName }); // not the "Review cycles" list
    const table = page.getByRole("table", { name: `Reviews in ${cycleName}` });
    await page.getByLabel("Search by name").fill("Ayla Demir"); // 238 people, 25 to a page
    const ayla = table.getByRole("row").filter({ hasText: "Ayla Demir" });
    await expect(ayla.getByText("Submitted").first()).toBeVisible();
    // The table sits below the cycle list: bring its section to the top for the screenshot.
    await page.getByRole("heading", { name: "People in a cycle" }).evaluate((el) => el.scrollIntoView({ block: "start" }));
    await numberedShot(page, 49, "review-cycles-overview");
    await ayla.getByRole("link", { name: "Calibrate Ayla Demir" }).click();

    await expect(page.getByRole("heading", { name: "Ayla Demir", level: 1 })).toBeVisible();
    const calibration = page.getByRole("form", { name: "Calibration" });
    await rate(calibration, "Final rating", 4, "Exceeds expectations");
    await calibration.getByLabel("Reason for the rating").fill(`Strong cross-team impact. ${run}`);
    await calibration.getByRole("button", { name: "Save calibration" }).click();
    await expect(toast(page, "Calibration saved")).toBeVisible();

    await page.goto("/admin/review-cycles");
    const row = cycleRow(page);
    await row.getByRole("button", { name: /^Release results/ }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText(/Ratings become final and employees can read their results/)).toBeVisible();
    await expect(dialog.getByText(/You cannot undo this/)).toBeVisible();
    await numberedShot(page, 50, "release-warning");
    await dialog.getByRole("button", { name: "Release results", exact: true }).click();
    await expect(row.getByText("Released", { exact: true })).toBeVisible();
    await expect(row.getByRole("button", { name: /^Release results/ })).toHaveCount(0); // nothing after the last phase
    await signOut(page);
  });

  test("the employee reads the released result", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto(`/performance/reviews/${cycleId}`);
    await expect(page.getByText("Your rating: 4 of 5, Exceeds expectations")).toBeVisible();
    await expect(page.getByText("HR adjusted this rating after comparing teams.")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Your manager's review" })).toBeVisible();
    await numberedShot(page, 51, "released-result");
    await signOut(page);
  });
});
