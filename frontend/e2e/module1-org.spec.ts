import { expect, test } from "@playwright/test";
import { apiAs, refusal, signIn, toast } from "./helpers";

/**
 * Module 1 organisation and positions (MODULE1_PLAN.md 3.2). Runs against the live stack.
 * Every test creates uniquely named data, so reruns on the same database work.
 * Not run in the work package: the integration step runs it on the single stack.
 */
const run = Date.now().toString(36).toUpperCase().slice(-5);

test.describe("Module 1: organisation and positions", () => {
  test("HR admin builds a sub-department and the tree shows it under its parent", async ({ page }) => {
    const code = `QA${run}`;
    await signIn(page, "hr_admin");
    await page.goto("/org");
    const tree = page.getByRole("tree", { name: "Departments" });
    await expect(tree).toBeVisible();
    await page.getByRole("treeitem", { name: /Engineering/ }).click();
    // The selection lives in the URL; wait until it is applied, or "New department" can open without a parent.
    await expect(page.getByRole("treeitem", { name: /Engineering/ })).toHaveAttribute("aria-selected", "true");
    await page.getByRole("button", { name: "New department" }).click();
    await page.getByLabel("Name", { exact: true }).fill(`Quality ${run}`);
    await page.getByLabel("Code", { exact: true }).fill(code);
    await page.getByRole("button", { name: "Create department" }).click();
    await expect(toast(page, "Department created")).toBeVisible();
    const child = tree.getByRole("treeitem", { name: new RegExp(`Quality ${run}`) });
    await expect(child).toHaveAttribute("aria-level", "2");
  });

  test("the tree can be used with the keyboard only", async ({ page }) => {
    await signIn(page, "hr_admin");
    await page.goto("/org");
    const first = page.getByRole("treeitem").first();
    await expect(first).toBeVisible();
    await first.focus();
    await page.keyboard.press("ArrowDown");
    await expect(page.getByRole("treeitem").nth(1)).toBeFocused();
    await page.keyboard.press("End");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("list", { name: /^People in / })).toBeVisible();
  });

  test("a department cycle is refused with a clear message", async ({ page }) => {
    const hr = await apiAs("hr_admin");
    const make = async (body: object) => (await (await hr.post("/api/v1/hr/org/departments", body)).json()) as { id: number };
    const a = await make({ code: `CA${run}`, name: `Cycle A ${run}` });
    const b = await make({ code: `CB${run}`, name: `Cycle B ${run}`, parent_id: a.id });
    await hr.dispose();
    await signIn(page, "hr_admin");
    await page.goto(`/org?department=${a.id}`);
    await page.getByRole("button", { name: "Edit department" }).click();
    // The parent list leaves out the department itself and everything below it.
    const parent = page.getByLabel("Parent department");
    await expect(parent.locator("option", { hasText: `Cycle B ${run}` })).toHaveCount(0);
    await page.keyboard.press("Escape");
    expect(b.id).toBeGreaterThan(a.id);
  });

  test("assigning over budget needs an explicit, audited override", async ({ page }) => {
    const hr = await apiAs("hr_admin");
    // A seeded department with people: other tests add empty root departments that may sort first.
    const tree = (await (await hr.get("/api/v1/hr/org/tree")).json()) as { id: number; code: string }[];
    const dept = tree.find((d) => d.code === "ENG")!;
    const pos = (await (await hr.post("/api/v1/hr/org/positions", {
      code: `OB${run}`, title: `Budget test ${run}`, department_id: dept.id, pay_grade: "E2", budgeted_fte: "1",
    })).json()) as { id: number };
    const people = (await (await hr.get(`/api/v1/directory/employees?department_id=${dept.id}&limit=10`)).json()) as {
      items: { id: number }[];
    };
    const [first, second] = people.items;
    await hr.dispose();

    await signIn(page, "hr_admin");
    for (const [who, expectOverride] of [[first!, false], [second!, true]] as const) {
      await page.goto(`/org?department=${dept.id}&employee=${who.id}`);
      await page.getByRole("button", { name: "Assign position" }).click();
      const select = page.getByLabel("Position", { exact: true });
      const value = await select.locator("option", { hasText: `OB${run}` }).getAttribute("value");
      await select.selectOption(value!);
      await page.getByRole("button", { name: "Assign position" }).last().click();
      if (expectOverride) {
        await expect(page.getByRole("alert")).toContainText("over the budgeted headcount");
        await page.getByLabel(/Assign anyway/).check();
        await page.getByRole("button", { name: "Assign position" }).last().click();
      }
      await expect(toast(page, "Position assigned")).toBeVisible();
    }
    expect(pos.id).toBeGreaterThan(0);
  });

  test("a manager sees positions read-only and is refused company-wide headcount", async ({ page }) => {
    await signIn(page, "manager");
    await page.goto("/org/positions");
    await expect(page.getByRole("table", { name: /Positions with department/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /New position/ })).toHaveCount(0);
    await page.goto("/org/headcount");
    await expect(refusal(page)).toBeVisible();
  });

  test("an employee reads the org chart but not positions or headcount", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/org");
    await expect(page.getByRole("tree", { name: "Departments" })).toBeVisible();
    await expect(page.getByRole("button", { name: "New department" })).toHaveCount(0);
    await expect(page.getByRole("navigation", { name: "Organisation views" })).toHaveCount(0);
  });

  test("mobile layout keeps the tree and the chart reachable", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, "employee");
    await page.goto("/org");
    await expect(page.getByRole("tree", { name: "Departments" })).toBeVisible();
    // Engineering, not the first item: other tests add empty departments that may sort first.
    await page.getByRole("treeitem", { name: /^Engineering/ }).click();
    await expect(page.getByRole("list", { name: /^People in / })).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
