import { expect, type Page } from "@playwright/test";

// Fictional demo accounts from backend/app/seed.py (local demo data only).
export const PASSWORD = process.env.PEOPLEOS_DEMO_PASSWORD ?? "PeopleOS-demo-2026";
export const USERS = {
  employee: "ayla.demir@corvane.example",
  manager: "mert.kaya@corvane.example",
  hr_specialist: "selin.aydin@corvane.example",
  hr_admin: "deniz.arslan@corvane.example",
  system_admin: "ops.admin@corvane.example",
  auditor: "audit@corvane.example",
} as const;

export async function signIn(page: Page, role: keyof typeof USERS) {
  await page.goto("/login");
  await page.getByLabel("Work email").fill(USERS[role]);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

export async function shot(page: Page, name: string) {
  await page.waitForTimeout(400); // let entrance transitions settle
  await page.screenshot({ path: `../docs/screenshots/${name}.png`, fullPage: false });
}
