import { expect, test, type Page } from "@playwright/test";
import { apiAs, numberedShot, signIn, toast } from "./helpers";
import { currentWeekKey, mondayOf, shiftWeek } from "../src/features/time/weeks";

/**
 * Module 1 employee self-service, end to end. Written for the live stack; run it with the
 * servers up (see playwright.config.ts). Not run in the work package that wrote it.
 * The phone numbers carry a run id, so a second run finds fresh values.
 */
const run = Date.now().toString().slice(-6);
const PHONE = `+90 532 ${run.slice(0, 3)} ${run.slice(3)}`;

/** A valid Turkish IBAN from 22 digits: the check digits come from mod 97 (ISO 13616). */
function trIban(bban: string): string {
  const digits = (bban + "TR00").replace(/[A-Z]/g, (c) => String(c.charCodeAt(0) - 55));
  let rest = 0;
  for (const d of digits) rest = (rest * 10 + Number(d)) % 97;
  return `TR${String(98 - rest).padStart(2, "0")}${bban}`;
}
const NEW_IBAN = trIban(`00061005${run.padStart(14, "7")}`);

const PHONE_VIEW = { width: 390, height: 844 };

async function signOut(page: Page) {
  await page.getByRole("button", { name: /^Account:/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await page.waitForURL(/\/login/);
}

/**
 * Ayla records a day and sends a week that is still empty, so the manager always has something to
 * approve whatever earlier runs did. Returns the week key, for example 2026-W40.
 */
async function sendAFreeWeekAsEmployee(): Promise<string> {
  const api = await apiAs("employee");
  try {
    const me = (await (await api.get("/api/v1/me")).json()) as { employee_id: number };
    for (let back = 9; back < 60; back++) {
      const week = shiftWeek(currentWeekKey(), -back);
      const sheet = await api.get(`/api/v1/hr/time/timesheets/${me.employee_id}?week=${week}`);
      if (((await sheet.json()) as { status: string }).status !== "none") continue;
      const day = mondayOf(week).toISOString().slice(0, 10);
      const added = await api.post("/api/v1/hr/time/entries", { work_date: day, start: "09:00", end: "17:30" });
      expect(added.ok(), "hours were added").toBeTruthy();
      const drafted = (await (await api.get(`/api/v1/hr/time/timesheets/${me.employee_id}?week=${week}`)).json()) as { timesheet_id: number };
      const sent = await api.post(`/api/v1/hr/time/timesheets/${drafted.timesheet_id}/submit`, {});
      expect(sent.ok(), "the week was sent").toBeTruthy();
      return week;
    }
  } finally {
    await api.dispose();
  }
  throw new Error("No free week found in the last 60 weeks");
}

async function noSideScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "the page scrolls sideways").toBeLessThanOrEqual(0);
}

/** Every control inside the main area is at least 44 px tall on a phone. */
async function touchTargetsAreBigEnough(page: Page) {
  const small = await page.evaluate(() => {
    const out: string[] = [];
    const controls = document.querySelectorAll("main button, main a, main input, main select, main textarea");
    for (const el of controls) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue; // not shown
      if (r.height < 43.5) out.push(`${el.tagName} "${(el.textContent ?? el.getAttribute("aria-label") ?? "").trim().slice(0, 30)}" ${Math.round(r.height)}px`);
    }
    return out;
  });
  expect(small, "controls under 44 px").toEqual([]);
}

/** Clears a pending bank change left by an earlier run, so the flow can start clean. */
async function clearPendingBankChange() {
  const ayla = await apiAs("employee");
  const account = (await (await ayla.get("/api/v1/hr/me/bank-account")).json()) as { pending_change: { id: number } | null };
  await ayla.dispose();
  if (!account.pending_change) return;
  const hr = await apiAs("hr_admin");
  await hr.post(`/api/v1/hr/bank-changes/${account.pending_change.id}/decide`, { decision: "reject", note: "e2e clean-up" });
  await hr.dispose();
}

test.describe("Module 1: employee self-service", () => {
  test("employee updates phone and sees it on My HR at 390 px", async ({ page }) => {
    await page.setViewportSize(PHONE_VIEW);
    await signIn(page, "employee");
    await page.goto("/me/profile");
    await expect(page.getByRole("heading", { name: "My profile", level: 1 })).toBeVisible();
    await noSideScroll(page);
    await touchTargetsAreBigEnough(page);
    await page.getByLabel("Mobile phone").fill(PHONE);
    await page.getByRole("button", { name: "Save details" }).click();
    await expect(toast(page, "Details saved")).toBeVisible();
    await numberedShot(page, 35, "ess-profile-390");

    await page.goto("/me");
    await expect(page.getByRole("heading", { name: "My HR", level: 1 })).toBeVisible();
    await expect(page.getByText(PHONE)).toBeVisible();
    await expect(page.getByRole("heading", { name: "Leave balances" })).toBeVisible();
    await noSideScroll(page);
    await touchTargetsAreBigEnough(page);
    await numberedShot(page, 36, "ess-my-hr-390");
  });

  test("every self-service page fits a phone: no sideways scroll, big touch targets", async ({ page }) => {
    await page.setViewportSize(PHONE_VIEW);
    await signIn(page, "employee");
    for (const [path, title] of [
      ["/me", "My HR"],
      ["/me/profile", "My profile"],
      ["/me/documents", "My documents"],
    ] as const) {
      await page.goto(path);
      await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
      await expect(page.getByRole("heading", { level: 2 }).first()).toBeVisible();
      await noSideScroll(page);
      await touchTargetsAreBigEnough(page);
    }
    await signOut(page);

    await signIn(page, "manager");
    await page.goto("/team");
    await expect(page.getByRole("heading", { name: "My team", level: 1 })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Your team" })).toBeVisible();
    await noSideScroll(page);
    await touchTargetsAreBigEnough(page);
    await numberedShot(page, 37, "ess-team-390");
  });

  test("employee asks to change the bank account, HR approves, the masked account follows", async ({ page }) => {
    await clearPendingBankChange();
    await signIn(page, "employee");
    await page.goto("/me/profile");
    await page.getByRole("button", { name: "Change bank account" }).click();
    const dialog = page.getByRole("dialog", { name: "Change bank account" });
    await dialog.getByLabel("IBAN").fill(`${NEW_IBAN.slice(0, 4)} ${NEW_IBAN.slice(4)}`);
    await dialog.getByRole("button", { name: "Send to HR" }).click();
    await expect(toast(page, "Change sent to HR")).toBeVisible();
    await expect(page.locator("main").getByRole("status")).toContainText("Waiting for HR"); // not the toast's live region
    await expect(page.getByRole("button", { name: "Change bank account" })).toBeDisabled();
    await expect(page.getByText(NEW_IBAN)).toHaveCount(0); // the full IBAN is never shown again
    await signOut(page);

    await signIn(page, "hr_admin");
    await page.goto("/hr/bank-changes");
    await page.getByRole("button", { name: "Review bank change for Ayla Demir" }).click();
    await page.getByRole("dialog", { name: "Bank change request" }).getByRole("button", { name: "Approve" }).click();
    await expect(toast(page, "Bank change approved")).toBeVisible();
    await signOut(page);

    await signIn(page, "employee");
    await page.goto("/me/profile");
    const last4 = NEW_IBAN.slice(-4);
    await expect(page.getByText(new RegExp(`${last4.slice(0, 2)} ${last4.slice(2)}$`)).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Change bank account" })).toBeEnabled();
  });

  test("an invalid IBAN is refused under the IBAN field", async ({ page }) => {
    await clearPendingBankChange();
    await signIn(page, "employee");
    await page.goto("/me/profile");
    await page.getByRole("button", { name: "Change bank account" }).click();
    const dialog = page.getByRole("dialog", { name: "Change bank account" });
    await dialog.getByLabel("IBAN").fill("TR12 3456 7890 1234 5678 9012 34");
    await dialog.getByRole("button", { name: "Send to HR" }).click();
    await expect(dialog.getByText("The IBAN is not valid.")).toBeVisible();
  });

  test("employee uploads a certificate, downloads it and deletes it", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/me/documents");
    await page.getByRole("button", { name: "Upload a document" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Upload a document" });
    await dialog.getByLabel("File").setInputFiles({
      name: `first-aid-${run}.pdf`,
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4\n%fictional e2e file\n"),
    });
    await dialog.getByRole("button", { name: "Upload", exact: true }).click();
    await expect(toast(page, "Document added")).toBeVisible();
    const title = `first-aid-${run}`;
    await expect(page.getByText(title)).toBeVisible();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: `Download ${title}` }).click();
    expect((await download).suggestedFilename()).toBe(`first-aid-${run}.pdf`);
    await numberedShot(page, 38, "ess-documents");
    await page.getByRole("button", { name: `Delete ${title}` }).click();
    await page.getByRole("dialog", { name: "Delete this document?" }).getByRole("button", { name: "Delete document" }).click();
    await expect(page.getByText(title)).toHaveCount(0);
  });

  test("a wrong file type is refused", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/me/documents");
    await page.getByRole("button", { name: "Upload a document" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Upload a document" });
    await dialog.getByLabel("File").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
    await dialog.getByRole("button", { name: "Upload", exact: true }).click();
    await expect(dialog.getByText("Only PDF, PNG and JPEG files are accepted.")).toBeVisible();
  });

  test("manager sees the team without pay, and an employee cannot open the team page", async ({ page }) => {
    await signIn(page, "manager");
    await page.goto("/team");
    await expect(page.getByRole("heading", { name: "My team", level: 1 })).toBeVisible();
    await expect(page.getByText("Ayla Demir").first()).toBeVisible();
    const text = (await page.locator("main").innerText()).toLowerCase();
    for (const word of ["salary", "annual base", "gross pay", "bonus"]) expect(text).not.toContain(word);
    await numberedShot(page, 39, "ess-team");
    await signOut(page);

    await signIn(page, "employee");
    await page.goto("/team");
    await expect(page.getByRole("heading", { name: "My team", level: 1 })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Team", exact: true })).toHaveCount(0);
  });

  test("manager approves a report's hours from the team page", async ({ page }) => {
    // The test sends its own week, so it does not depend on the seed or on what earlier runs decided.
    const week = await sendAFreeWeekAsEmployee();
    await signIn(page, "manager");
    await page.goto("/team");
    // Case-sensitive on purpose: the success toast says "Ayla Demir: hours for <week>" and would match a plain hasText.
    const rowText = new RegExp(`^Hours for ${week}:`);
    const row = page.getByRole("listitem").filter({ has: page.getByText(rowText) });
    await expect(row.getByText("Ayla Demir")).toBeVisible();
    await row.getByRole("button", { name: "Approve hours of Ayla Demir" }).click();
    await expect(page.getByText("Approved", { exact: true }).first()).toBeVisible();
    await expect(page.getByText(rowText)).toHaveCount(0); // the pending row itself is gone, not just the toast
  });
});
