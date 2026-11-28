import { expect, test, type Page } from "@playwright/test";
import { apiAs, signIn } from "./helpers";

/**
 * Module 1, work package 1a (HRIS): hire, employee file, terminate, and who sees what.
 * Runs against the live stack. Every test creates its own people with unique emails and names,
 * so a rerun on the same database works and nothing depends on the seed beyond its demo accounts.
 */
const run = Date.now().toString(36);
const today = new Date().toISOString().slice(0, 10);

/** Creates an employee through the API (the flow under test is still driven through the UI). */
async function createEmployee(suffix: string) {
  const hr = await apiAs("hr_specialist");
  const departments = (await (await hr.get("/api/v1/directory/departments")).json()) as { id: number }[];
  const res = await hr.post("/api/v1/hr/employees", {
    first_name: "Test",
    last_name: `Leaver${run}${suffix}`,
    work_email: `leaver.${run}.${suffix}@corvane.example`,
    job_title: "Support analyst",
    department_id: departments[0]!.id,
    location: "Istanbul",
    employment_type: "full_time",
    birth_date: "1992-03-14",
    phone: "+90 532 555 0142",
    home_city: "Izmir",
    contract_type: "permanent",
    start_date: "2025-01-06",
  });
  expect(res.status()).toBe(201);
  const person = (await res.json()) as { id: number; last_name: string };
  await hr.dispose();
  return person;
}

async function noHorizontalScroll(page: Page) {
  return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
}

test.describe("Module 1 HRIS: hire form and employee file", () => {
  test("HR specialist hires a person: the file opens with a Hired row and an active contract", async ({ page }) => {
    await signIn(page, "hr_specialist");
    await page.goto("/people/new");
    await expect(page.getByRole("heading", { level: 1, name: "Hire an employee" })).toBeVisible();

    await page.getByLabel("First name", { exact: true }).fill("Nova");
    await page.getByLabel("Last name", { exact: true }).fill(`Hired${run}`);
    await page.getByLabel("Work email", { exact: true }).fill(`nova.${run}@corvane.example`);
    await page.getByLabel("Date of birth", { exact: true }).fill("1993-07-21");
    await page.getByLabel("Phone", { exact: true }).fill("+90 532 555 0177");
    await page.getByLabel("Home city", { exact: true }).fill("Ankara");
    await page.getByLabel("Job title", { exact: true }).fill("Data analyst");
    await page.getByLabel("Department", { exact: true }).selectOption({ index: 1 });
    await page.getByLabel("Location", { exact: true }).fill("Istanbul");
    await page.getByLabel("Employment type", { exact: true }).selectOption("full_time");
    await page.getByLabel("Contract type", { exact: true }).selectOption("permanent");
    await page.getByLabel("Start date", { exact: true }).fill(today);
    // A permanent contract has no end date field.
    await expect(page.getByLabel("End date")).toHaveCount(0);
    await page.getByRole("button", { name: "Hire employee" }).click();

    await page.waitForURL(/\/people\/\d+$/);
    await expect(page.getByRole("heading", { level: 1, name: `Nova Hired${run}` })).toBeVisible();

    await page.getByRole("tab", { name: "Job" }).click();
    await expect(page.getByText("Hired", { exact: true })).toBeVisible();
    await expect(page).toHaveURL(/\?tab=job$/);

    await page.getByRole("tab", { name: "Contracts" }).click();
    const row = page.getByRole("row", { name: /Permanent/ });
    await expect(row).toBeVisible();
    await expect(row.getByText("Active", { exact: true })).toBeVisible();
  });

  test("the hire form names what is missing and shows a taken email under the email field", async ({ page }) => {
    await signIn(page, "hr_specialist");
    await page.goto("/people/new");
    await page.getByRole("button", { name: "Hire employee" }).click();
    await expect(page.getByText("Enter a first name.")).toBeVisible();
    await expect(page.getByText("Choose a department.")).toBeVisible();
    // The seed's demo account already owns this address.
    await page.getByLabel("First name", { exact: true }).fill("Dup");
    await page.getByLabel("Last name", { exact: true }).fill("Licate");
    await page.getByLabel("Work email", { exact: true }).fill("ayla.demir@corvane.example");
    await page.getByLabel("Date of birth", { exact: true }).fill("1990-01-01");
    await page.getByLabel("Phone", { exact: true }).fill("+90 532 555 0100");
    await page.getByLabel("Home city", { exact: true }).fill("Izmir");
    await page.getByLabel("Job title", { exact: true }).fill("Analyst");
    await page.getByLabel("Department", { exact: true }).selectOption({ index: 1 });
    await page.getByLabel("Location", { exact: true }).fill("Istanbul");
    await page.getByLabel("Employment type", { exact: true }).selectOption("full_time");
    await page.getByLabel("Contract type", { exact: true }).selectOption("permanent");
    await page.getByLabel("Start date", { exact: true }).fill(today);
    await page.getByRole("button", { name: "Hire employee" }).click();
    await expect(page.getByText("That work e-mail is already in use.")).toBeVisible();
    await expect(page.getByLabel("Work email", { exact: true })).toHaveAttribute("aria-invalid", "true");
    await expect(page).toHaveURL(/\/people\/new$/);
  });

  test("HR administrator terminates a person: the file says they left and search no longer finds them", async ({ page }) => {
    const leaver = await createEmployee("a");
    await signIn(page, "hr_admin");
    await page.goto(`/people/${leaver.id}?tab=job`);
    await page.getByRole("button", { name: "Terminate employment" }).click();
    const dialog = page.getByRole("dialog", { name: "Terminate employment" });
    await expect(dialog.getByText("This ends the contract and removes the person from search. The record stays.")).toBeVisible();
    await dialog.getByLabel("Last day of employment").fill(today);
    await dialog.getByLabel("Reason").selectOption("resignation");
    await dialog.getByRole("button", { name: "Terminate employment" }).click();

    await expect(page.getByText("Left the company", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Edit job" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Terminate employment" })).toHaveCount(0);

    await page.goto("/directory");
    await page.getByLabel("Search by name or job title").fill(leaver.last_name);
    await expect(page.getByText(/No one matches/)).toBeVisible();
  });

  test("an employee sees their own contracts, but a colleague's file has no Contracts or Documents tab", async ({ page }) => {
    const api = await apiAs("employee");
    const self = ((await (await api.get("/api/v1/me")).json()) as { employee_id: number }).employee_id;
    const list = (await (await api.get("/api/v1/directory/employees?limit=10&offset=0")).json()) as { items: { id: number }[] };
    const colleague = list.items.find((p) => p.id !== self)!;
    await api.dispose();

    await signIn(page, "employee");
    await page.goto(`/people/${self}?tab=contracts`);
    await expect(page.getByRole("tab", { name: "Contracts" })).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("heading", { level: 2, name: "Contracts" })).toBeVisible();
    await expect(page.getByRole("button", { name: "New contract" })).toHaveCount(0);

    await page.goto(`/people/${colleague.id}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("tab", { name: "Profile" })).toBeVisible();
    await expect(page.getByRole("tab", { name: "Contracts" })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Documents" })).toHaveCount(0);
  });

  test("the employee file and the hire form fit a 390 px screen without sideways scrolling", async ({ page }) => {
    const person = await createEmployee("b");
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, "hr_admin");
    for (const tab of ["profile", "job", "contracts", "qualifications", "documents"]) {
      await page.goto(`/people/${person.id}?tab=${tab}`);
      await expect(page.getByRole("heading", { level: 1, name: new RegExp(`Leaver${run}b`) })).toBeVisible();
      await expect(page.getByRole("tab", { selected: true })).toBeVisible();
      expect(await noHorizontalScroll(page), `tab ${tab}`).toBe(true);
    }
    await page.goto("/people/new");
    await expect(page.getByRole("heading", { level: 1, name: "Hire an employee" })).toBeVisible();
    expect(await noHorizontalScroll(page), "hire form").toBe(true);
  });
});
