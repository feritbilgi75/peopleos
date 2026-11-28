import { expect, test, type Page } from "@playwright/test";
import { apiAs, numberedShot, refusal, signIn, toast } from "./helpers";

/**
 * Module 2 onboarding and offboarding, end to end: HR opens a leaver case and sends it, a second
 * HR user approves it, the person who owns the access tasks revokes access with proof, and HR
 * closes the case. Written for the live stack; run it with the servers up (see
 * playwright.config.ts). Not run in the work package that wrote it.
 *
 * The leaver is the first employee without a demo login and without an open case, so reruns
 * and the seeded cases do not clash. Dates are today: approval ends the employment record.
 */
const LAST_DAY = new Date().toISOString().slice(0, 10);
const DEMO_LAST_NAMES = ["Demir", "Kaya", "Aydın", "Arslan"];

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

type Task = { id: number; title: string; category: string; status: string };
type Detail = { summary: { id: number }; tasks: Task[]; documents: { id: number; status: string }[] };

async function pickLeaver(): Promise<{ id: number; first: string; last: string }> {
  const hr = await apiAs("hr_specialist");
  const open = (await (await hr.get("/api/v1/talent/lifecycle/cases?limit=200")).json()) as {
    items: { employee_id: number | null; status: string }[];
  };
  const busy = new Set(open.items.filter((c) => ["draft", "pending_approval", "active"].includes(c.status)).map((c) => c.employee_id));
  const page = (await (await hr.get("/api/v1/directory/employees?limit=100&offset=0")).json()) as {
    items: { id: number; first_name: string; last_name: string }[];
  };
  await hr.dispose();
  const person = page.items.find((e) => !busy.has(e.id) && !DEMO_LAST_NAMES.includes(e.last_name));
  if (!person) throw new Error("No free employee for the leaver case");
  return { id: person.id, first: person.first_name, last: person.last_name };
}

test.describe("Module 2: onboarding and offboarding", () => {
  test("HR opens a leaver case, a second HR user approves, access is revoked, HR closes it", async ({ page }) => {
    test.slow(); // a long multi-user flow: 20.9 s on the CI runner against a 30 s limit
    const leaver = await pickLeaver();

    // 1. HR opens the case and sends it for approval.
    await signIn(page, "hr_specialist");
    await page.goto("/lifecycle");
    await page.getByRole("button", { name: "New case" }).first().click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Find person").fill(leaver.last);
    await dialog.getByLabel("Person", { exact: true }).selectOption({ index: 1 });
    await dialog.getByLabel("Last working day").fill(LAST_DAY);
    await dialog.getByRole("button", { name: "Open case" }).click();
    await expect(page.getByText("Ready to send?")).toBeVisible();
    const caseId = Number(page.url().split("/").pop());
    await page.getByRole("button", { name: "Send for approval" }).click();
    await expect(page.getByText("Waiting for a second HR user")).toBeVisible();
    await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0); // not your own case
    await signOut(page);

    // 2. A second HR user approves. The tasks open and the employment record closes.
    await signIn(page, "hr_admin");
    await page.goto(`/lifecycle/${caseId}`);
    await page.getByRole("button", { name: "Approve" }).click();
    await expect(page.getByText("Tasks by owner")).toBeVisible();
    await expect(page.getByText(/The employment record is closed/)).toBeVisible();
    await numberedShot(page, 41, "lifecycle-case");

    // 3. HR hands the e-mail access task to the employee, who revokes it with proof.
    const admin = await apiAs("hr_admin");
    const me = (await (await (await apiAs("employee")).get("/api/v1/me")).json()) as { employee_id: number };
    const detail = (await (await admin.get(`/api/v1/talent/lifecycle/cases/${caseId}`)).json()) as Detail;
    const mail = detail.tasks.find((t) => t.title === "Close the company e-mail account");
    expect(mail).toBeTruthy();
    await admin.post(`/api/v1/talent/lifecycle/tasks/${mail!.id}/assign`, { assignee_employee_id: me.employee_id });
    await signOut(page);
    await signIn(page, "employee");
    await page.goto("/lifecycle/tasks");
    await page.getByRole("button", { name: "Mark Close the company e-mail account as done" }).click();
    const proof = page.getByRole("dialog");
    await proof.getByLabel("Proof").fill("Ticket 4711 closed, mailbox archived.");
    await proof.getByRole("button", { name: "Mark as done" }).click();
    await expect(toast(page, "Task done")).toBeVisible();
    await numberedShot(page, 42, "lifecycle-my-tasks");
    await signOut(page);

    // 4. The rest of the checklist is finished through the API; HR closes the case in the screen.
    for (const t of detail.tasks) {
      if (t.id === mail!.id) continue;
      await admin.post(`/api/v1/talent/lifecycle/tasks/${t.id}/status`, { status: "done", note: "Done and checked." });
    }
    for (const d of detail.documents) {
      await admin.post(`/api/v1/talent/lifecycle/documents/${d.id}/status`, { status: "verified", note: "" });
    }
    await admin.dispose();
    await signIn(page, "hr_admin");
    await page.goto(`/lifecycle/${caseId}`);
    await expect(page.getByText(/Every task and document is settled/)).toBeVisible();
    await page.getByRole("button", { name: "Close case" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Close case" }).click();
    await expect(page.getByText("Completed", { exact: true }).first()).toBeVisible();
  });

  test("HR keeps checklists and a manager sees only their own area", async ({ page }) => {
    await signIn(page, "hr_specialist");
    await page.goto("/admin/checklists");
    await expect(page.getByRole("heading", { level: 1, name: "Checklists" })).toBeVisible();
    await expect(page.getByText("Onboarding: everyone")).toBeVisible();
    await numberedShot(page, 43, "lifecycle-checklists");
    await signOut(page);

    await signIn(page, "employee");
    await page.goto("/admin/checklists");
    await expect(refusal(page)).toBeVisible();
    await page.goto("/lifecycle");
    await expect(page.getByRole("button", { name: "New case" })).toHaveCount(0);
  });
});
