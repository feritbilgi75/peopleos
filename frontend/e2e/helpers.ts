import { expect, request, type Page } from "@playwright/test";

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

/**
 * A signed-in API client for setting up data without clicking through it (the flow under
 * test is still driven through the UI). Same cookie session and CSRF header as the SPA.
 */
export async function apiAs(role: keyof typeof USERS) {
  const baseURL = process.env.PEOPLEOS_E2E_URL ?? "http://localhost:5173";
  const ctx = await request.newContext({ baseURL });
  const login = await ctx.post("/api/v1/auth/login", { data: { email: USERS[role], password: PASSWORD } });
  expect(login.ok()).toBeTruthy();
  const csrf = (await ctx.storageState()).cookies.find((c) => c.name === "peopleos_csrf")?.value ?? "";
  const headers = { "X-PeopleOS-CSRF": csrf };
  return {
    get: (path: string) => ctx.get(path),
    post: (path: string, data: unknown) => ctx.post(path, { data, headers }),
    dispose: () => ctx.dispose(),
  };
}

export async function shot(page: Page, name: string) {
  await page.waitForTimeout(400); // let entrance transitions settle
  await page.screenshot({ path: `../docs/screenshots/${name}.png`, fullPage: false });
}
