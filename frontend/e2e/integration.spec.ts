import { expect, test } from "@playwright/test";
import { menuLabels, menuLink, numberedShot, signIn } from "./helpers";

/**
 * How Modules 1-3 hang together as one application: the menu per role, the way from the
 * directory to an employee file, breadcrumbs, the module guide. Screenshots 27 onwards.
 * Not run by the integration work package; typechecked and linted only.
 */
test.describe("Integrated application", () => {
  test("employee: the menu starts folded, opens by group and keeps pay and hiring out of sight", async ({ page }) => {
    await signIn(page, "employee", { foldedMenu: true });
    const nav = page.getByRole("navigation", { name: "Main" });
    await expect(nav.getByRole("button", { name: /HR services/ })).toHaveAttribute("aria-expanded", "false");
    await expect(menuLink(page, "Ask HR")).toHaveCount(0);
    await numberedShot(page, 27, "menu-employee-folded");
    await nav.getByRole("button", { name: /HR services/ }).click();
    await expect(menuLink(page, "Ask HR")).toBeVisible();
    await nav.getByRole("button", { name: /Core HR/ }).click();
    const labels = await menuLabels(page);
    expect(labels).toEqual(expect.arrayContaining(["My HR", "My time", "Leave", "Org chart"]));
    for (const hidden of ["Payroll", "Team time", "Absences", "Leave admin", "Hiring"]) expect(labels).not.toContain(hidden);
  });

  test("HR administrator: every manageable page is in the menu, and an employee file has a Pay tab", async ({ page }) => {
    await signIn(page, "hr_admin");
    const labels = await menuLabels(page);
    expect(labels).toEqual(expect.arrayContaining(["Team time", "Absences", "Leave admin", "Payroll", "Hiring", "Forecast", "Scenarios", "Request types"]));

    await menuLink(page, "People directory").click();
    await page.getByPlaceholder("Search by name or job title").fill("ayla demir");
    await page.getByRole("button", { name: "Ayla Demir" }).click();
    await page.getByRole("dialog").getByRole("link", { name: /Open file/ }).click();
    await expect(page).toHaveURL(/\/people\/\d+/);

    const crumbs = page.getByRole("navigation", { name: "Breadcrumb" });
    await expect(crumbs.getByRole("link", { name: "People directory" })).toBeVisible();
    await expect(crumbs.getByText("Employee file")).toHaveAttribute("aria-current", "page");

    await page.getByRole("tab", { name: "Pay" }).click();
    await expect(page.getByRole("link", { name: /Open pay runs/ })).toBeVisible();
    await numberedShot(page, 28, "employee-file-pay");
  });

  test("manager: the directory offers no hiring, the employee file no Pay tab", async ({ page }) => {
    await signIn(page, "manager");
    await menuLink(page, "People directory").click();
    await expect(page.getByRole("link", { name: /Hire someone/ })).toHaveCount(0);
    await expect(menuLink(page, "Payroll")).toHaveCount(0);
    await expect(menuLink(page, "Team time")).toBeVisible();
  });

  test("module guide: a built module is marked Implemented with links to its screens", async ({ page }) => {
    await signIn(page, "hr_admin");
    await menuLink(page, "Core HR").last().click(); // the entry under HRM modules
    await expect(page.getByRole("heading", { level: 1, name: /Core HR/ })).toBeVisible();
    // Fails until the platform catalogue (backend/app/platform/catalogue/catalogue.py) lists Module 1 as implemented.
    await expect(page.getByText("Implemented").first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Payroll", exact: true }).first()).toBeVisible();
    await numberedShot(page, 29, "module-1-implemented");
  });

  test("mobile (390 px): the menu opens as a drawer, folds by group and closes on Escape", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, "employee", { foldedMenu: true });
    await page.getByRole("button", { name: "Open navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await expect(drawer.getByRole("button", { name: /Talent/ })).toHaveAttribute("aria-expanded", "false");
    await numberedShot(page, 30, "mobile-menu-folded");
    await drawer.getByRole("button", { name: /Talent/ }).click();
    await expect(drawer.getByRole("link", { name: "Learning" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(drawer).toHaveCount(0);
  });
});
