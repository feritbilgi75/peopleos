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

/** Where the menu remembers which groups are open (src/layouts/railGroups.ts). */
const MENU_GROUPS_KEY = "peopleos.rail.groups";
const MENU_GROUPS = ["Core HR", "Talent", "People analytics", "HR services", "HRM modules", "Administration"];

/**
 * Signs in through the login form. The side menu folds its groups for people who can open many
 * pages, so by default every group starts open: a test can then click any menu entry without
 * first opening its group. Pass `foldedMenu` to see the menu as a person meets it the first time.
 */
export async function signIn(page: Page, role: keyof typeof USERS, { foldedMenu = false }: { foldedMenu?: boolean } = {}) {
  if (!foldedMenu) {
    await page.addInitScript(
      ([key, groups]) => {
        if (!localStorage.getItem(key!)) localStorage.setItem(key!, JSON.stringify(Object.fromEntries(groups!.map((g) => [g, true]))));
      },
      [MENU_GROUPS_KEY, MENU_GROUPS] as const,
    );
  }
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

/**
 * Screenshots 01-26 belong to the Module 4 report and keep their names. New ones are numbered
 * from 27 so the two series never collide: `numberedShot(page, 27, "menu-employee")`.
 */
export const FIRST_NEW_SHOT = 27;
export async function numberedShot(page: Page, n: number, slug: string) {
  if (!Number.isInteger(n) || n < FIRST_NEW_SHOT) throw new Error(`Screenshot numbers below ${FIRST_NEW_SHOT} are taken (got ${n}).`);
  await shot(page, `${n}-${slug}`);
}

/**
 * A toast by its text. Radix repeats a toast's text once more in a hidden live region for screen
 * readers, so a page-wide getByText finds two elements; this reads the visible toast only.
 * includeHidden: an open modal dialog marks the rest of the page, toasts included, aria-hidden.
 */
export const toast = (page: Page, text: string | RegExp) =>
  page.getByRole("region", { name: /Notifications \(/, includeHidden: true }).getByText(text);

/**
 * The refusal a person sees when their role does not allow a page: the route guard's 403 page
 * ("...this page") or a refused API call inside a page ("...access to this").
 */
export const refusal = (page: Page) => page.getByText(/^Your role doesn't include (this page|access to this)$/);

/** A menu entry in the main navigation, by its exact label. */
export const menuLink = (page: Page, name: string) => page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true });

/** The names of every menu entry the signed-in person can see, in order, in the open groups. */
export async function menuLabels(page: Page): Promise<string[]> {
  return page.getByRole("navigation", { name: "Main" }).getByRole("link").allInnerTexts().then((t) => t.map((s) => s.trim()));
}
