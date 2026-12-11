import { expect, test } from "@playwright/test";
import { shot, signIn } from "./helpers";

test.describe("Role-aware access (FR-PLAT-003, QA-SEC-002)", () => {
  test("employee: no governance navigation, direct URL shows 403 page, API refuses", async ({ page }) => {
    await signIn(page, "employee");
    const nav = page.getByRole("navigation", { name: "Main" });
    await expect(nav.getByRole("link", { name: /Audit log/ })).toHaveCount(0);
    await page.goto("/audit");
    await expect(page.getByRole("heading", { name: /role doesn't include this page/ })).toBeVisible();
    expect((await page.request.get("/api/v1/audit/events")).status()).toBe(403);
  });

  test("employee: peer profile is basic and peer compensation is refused by the API", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/directory?q=selin");
    await page.getByRole("button", { name: /Selin Aydın/ }).click();
    const sheet = page.getByRole("dialog");
    await expect(sheet.getByText("Basic profile", { exact: true })).toBeVisible();
    await expect(sheet.getByText("Date of birth")).toHaveCount(0);
    await expect(sheet.getByRole("tab", { name: "Compensation" })).toHaveCount(0);
    await shot(page, "05-directory-peer-basic");
    const id = new URL(page.url()).searchParams.get("employee");
    const res = await page.request.get(`/api/v1/directory/employees/${id}/compensation`);
    expect(res.status()).toBe(403);
    expect(await res.text()).not.toContain("annual_base");
  });

  test("manager: report's full profile and leave, but no compensation tab", async ({ page }) => {
    await signIn(page, "manager");
    await page.goto("/directory");
    await shot(page, "04-directory");
    await page.getByPlaceholder("Search by name or job title").fill("ayla demir");
    await page.getByRole("button", { name: "Ayla Demir" }).click();
    const sheet = page.getByRole("dialog");
    await expect(sheet.getByText("Reports to you")).toBeVisible();
    await expect(sheet.getByText("Date of birth")).toBeVisible();
    await sheet.getByRole("tab", { name: "Leave" }).click();
    await expect(sheet.getByText(/days left/).first()).toBeVisible();
    await expect(sheet.getByRole("tab", { name: "Compensation" })).toHaveCount(0);
    await shot(page, "06-directory-manager-report");
  });

  test("HR specialist: compensation visible", async ({ page }) => {
    await signIn(page, "hr_specialist");
    await page.goto("/directory?q=ayla%20demir");
    await page.getByRole("button", { name: "Ayla Demir" }).click();
    await page.getByRole("dialog").getByRole("tab", { name: "Compensation" }).click();
    await expect(page.getByRole("dialog").getByText("Annual base")).toBeVisible();
    await shot(page, "07-directory-hr-compensation");
  });

  test("auditor: audit log lists denials and verifies the chain", async ({ page }) => {
    await signIn(page, "auditor");
    await page.getByRole("link", { name: /Audit log/ }).click();
    await page.getByRole("button", { name: "Verify integrity" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Chain intact" })).toBeVisible(); // not the page-wide connection status region
    await page.getByLabel("Event type").selectOption("access.denied");
    await expect(page.getByRole("cell", { name: "Access denied" }).first()).toBeVisible();
    await shot(page, "08-audit-log");
  });

  test("system admin: health page; module pages show their build status", async ({ page }) => {
    await signIn(page, "system_admin");
    await page.getByRole("link", { name: /System health/ }).click();
    await expect(page.getByText("database: ok")).toBeVisible();
    await shot(page, "09-system-health");
    // All four modules are built now (catalogue.py), so Module 3's page says Implemented, not "Architecture only".
    await page.getByRole("link", { name: /People analytics/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: /People Analytics/i })).toBeVisible();
    await expect(page.getByText("Implemented").first()).toBeVisible();
    await expect(page.getByText(/not built in this prototype/)).toHaveCount(0);
    await page.getByRole("link", { name: /AI & automation/ }).click();
    await expect(page.getByText("Implemented").first()).toBeVisible();
    await expect(page.getByText(/was read as this module \(RC-001, 24 November 2026\)/)).toBeVisible();
    await shot(page, "10-module-4-implemented");
  });

  test("command palette jumps to permitted pages only", async ({ page }) => {
    await signIn(page, "employee");
    await page.keyboard.press("ControlOrMeta+k");
    await page.getByPlaceholder("Go to a page…").fill("audit");
    // Fuzzy search may match other pages' keywords, but never a page the role can't open.
    await expect(page.getByRole("option", { name: /Audit log/ })).toHaveCount(0);
    await expect(page.getByRole("option", { name: /System health/ })).toHaveCount(0);
    await page.getByPlaceholder("Go to a page…").fill("directory");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/directory/);
  });
});

test("mobile layout (390x844)", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, "employee"); // on mobile the rail is a drawer, opened below
  await expect(page.getByRole("button", { name: "Open navigation" })).toBeVisible();
  await shot(page, "11-mobile-overview");
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("dialog", { name: "Navigation" })).toBeVisible();
  await shot(page, "12-mobile-navigation");
});
