import { expect, test } from "@playwright/test";
import { PASSWORD, USERS, shot, signIn } from "./helpers";

test.describe("Authentication (FR-PLAT-001, FR-PLAT-002)", () => {
  test("protected pages redirect to sign-in", async ({ page }) => {
    await page.goto("/directory");
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
    await shot(page, "01-login");
  });

  test("wrong password shows an error and no session is created", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Work email").fill(USERS.employee);
    await page.getByLabel("Password", { exact: true }).fill("not-the-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toContainText("Email or password is incorrect");
    const me = await page.request.get("/api/v1/me");
    expect(me.status()).toBe(401);
    await shot(page, "02-login-error");
  });

  test("sign in, see overview, sign out revokes the session", async ({ page }) => {
    await signIn(page, "employee");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Ayla");
    await expect(page.getByText("Implemented").first()).toBeVisible();
    await expect(page.getByRole("region", { name: "Waiting for you" })).toBeVisible();
    await shot(page, "03-overview-employee");

    await page.getByRole("button", { name: /Account:/ }).click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);
    expect((await page.request.get("/api/v1/me")).status()).toBe(401);
  });

  test("session cookie is HttpOnly and not readable by page scripts", async ({ page, context }) => {
    await signIn(page, "employee");
    const cookies = await context.cookies();
    const session = cookies.find((c) => c.name === "peopleos_session");
    expect(session?.httpOnly).toBe(true);
    expect(session?.sameSite).toBe("Strict");
    const visible = await page.evaluate(() => document.cookie);
    expect(visible).not.toContain("peopleos_session");
    expect(PASSWORD.length).toBeGreaterThan(0);
  });
});
