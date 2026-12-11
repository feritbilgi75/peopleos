import { devices, expect, test, type Page } from "@playwright/test";
import { signIn } from "./helpers";

/**
 * PDF 1.2.5 "through web and mobile portals": the app opens from a service worker on a phone, and
 * says plainly what it can't do offline. This runs against the PRODUCTION build, because the worker
 * is registered there only:
 *
 *   npm run build && npx vite preview --port 4173      (the API on :8000, as for the other specs)
 *   PEOPLEOS_E2E_URL=http://localhost:4173 npx playwright test pwa-offline
 *
 * What it proves: the worker is active and keeps the app shell only; no API answer is ever stored;
 * offline, the shell opens and shows the offline page; after sign-out, no person's data is left on
 * the device; a write made offline is refused and never sent. Same phone profile as ess-mobile.spec.ts.
 * Screenshots go to the test output folder, not to docs/screenshots.
 */
// Playwright refuses defaultBrowserType inside a describe group, so it is taken out of the profile.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
const { defaultBrowserType: _browser, ...pixel } = devices["Pixel 7"];
const PHONE = { width: 390, height: 844 };
test.use({ ...pixel, viewport: PHONE, screen: PHONE, hasTouch: true, isMobile: true });
test.describe.configure({ timeout: 90_000 });

test.beforeEach(async ({ page }) => {
  await page.goto("/login");
  test.skip(!(await workerComesUp(page)), "the service worker is registered by the production build only: run this spec against `vite preview` (:4173)");
});

/** True when a worker is registered shortly after load (a dev server never registers one). */
async function workerComesUp(page: Page): Promise<boolean> {
  return expect
    .poll(() => page.evaluate(async () => (await navigator.serviceWorker.getRegistration()) !== undefined), { timeout: 5_000 })
    .toBe(true)
    .then(() => true, () => false);
}

/** The worker has finished installing (the shell crawl is done), is active and controls this page. */
async function workerInControl(page: Page) {
  await expect
    .poll(
      () =>
        page.evaluate(async () => {
          const reg = await navigator.serviceWorker.getRegistration();
          return reg?.active?.state === "activated" && navigator.serviceWorker.controller !== null;
        }),
      { timeout: 30_000, message: "the service worker takes control of the page" },
    )
    .toBe(true);
}

/** Every cache the page can see, as the paths it holds. */
async function cached(page: Page): Promise<Record<string, string[]>> {
  return page.evaluate(async () => {
    const out: Record<string, string[]> = {};
    for (const name of await caches.keys()) {
      const cache = await caches.open(name);
      out[name] = (await cache.keys()).map((r) => new URL(r.url).pathname);
    }
    return out;
  });
}
const allPaths = (c: Record<string, string[]>) => Object.values(c).flat();

function nextWeekday(after: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + after);
  while (d.getUTCDay() === 0 || d.getUTCDay() === 6) d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

/** What a request to the API does from the page right now: its status, or "network" when it never got an answer. */
const apiStatus = (page: Page, path: string) =>
  page.evaluate((p) => fetch(p, { credentials: "same-origin" }).then((r) => String(r.status), () => "network"), path);

test.describe("PDF 1.2.5: the web app works as a phone portal, with an app-shell service worker", () => {
  test("the worker is active, in scope of the whole app, served as a script that is never cached, and keeps the app shell only", async ({ page, request }) => {
    await workerInControl(page);
    const scope = await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())!.scope);
    expect(scope).toBe(new URL("/", page.url()).href);
    const res = await request.get("/sw.js");
    expect(res.status()).toBe(200);
    expect(res.headers()["content-type"]).toMatch(/javascript/);
    expect(res.headers()["cache-control"] ?? "").toMatch(/no-cache|no-store|max-age=0/);
    const body = await res.text();
    expect(body).not.toContain("__BUILD_ID__"); // the build stamped it

    const c = await cached(page);
    const names = Object.keys(c);
    expect(names).toHaveLength(1);
    expect(names[0]).toMatch(/^peopleos-shell-[0-9a-f]{12}$/);
    const paths = allPaths(c);
    expect(paths).toContain("/");
    expect(paths).toContain("/manifest.webmanifest");
    expect(paths.some((p) => /^\/assets\/index-.*\.js$/.test(p))).toBe(true);
    expect(paths.some((p) => /^\/assets\/.*\.woff2$/.test(p)), "the font is kept, so the offline page looks like the app").toBe(true);
    expect(paths.filter((p) => !(p === "/" || p === "/favicon.svg" || p === "/manifest.webmanifest" || p.startsWith("/assets/") || p.startsWith("/brand/")))).toEqual([]);
  });

  test("signed in and working, no API answer is ever stored", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/me");
    await expect(page.getByRole("heading", { name: "My HR", level: 1 })).toBeVisible();
    await workerInControl(page);
    // the page really did call the API, so an empty list below means something
    const calls = await page.evaluate(() => performance.getEntriesByType("resource").filter((e) => e.name.includes("/api/")).length);
    expect(calls).toBeGreaterThan(0);
    await page.goto("/leave");
    await expect(page.getByRole("heading", { name: "Leave", level: 1 })).toBeVisible();
    const paths = allPaths(await cached(page));
    expect(paths.filter((p) => p.startsWith("/api") || p.startsWith("/health"))).toEqual([]);
  });

  test("offline, the app opens from the worker and says so; the API is not answered from a stored copy", async ({ page, context }, testInfo) => {
    await signIn(page, "employee");
    await page.goto("/me");
    await expect(page.getByRole("heading", { name: "My HR", level: 1 })).toBeVisible();
    await workerInControl(page);
    expect(await apiStatus(page, "/api/v1/me")).toBe("200"); // online: the real answer

    await context.setOffline(true);
    expect(await apiStatus(page, "/api/v1/me"), "no stored copy of the API answer").toBe("network");
    expect(await apiStatus(page, "/api/v1/hr/me/profile-changes"), "no stored copy of any API answer").toBe("network");

    // a cold open of any route: the page comes from the worker, the data does not
    await page.goto("/me/profile");
    await expect(page.getByRole("heading", { name: "You are offline", level: 1 })).toBeVisible();
    await expect(page.getByText(/changes can't be saved/i)).toBeVisible();
    const text = await page.locator("body").innerText();
    expect(text).not.toMatch(/Ayla|Demir|corvane\.example/i); // no name, no e-mail from the last session
    expect(page.url()).toContain("/me/profile");
    await page.waitForTimeout(700); // let the entrance settle before the picture
    await page.screenshot({ path: testInfo.outputPath("offline-390.png") });
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.screenshot({ path: testInfo.outputPath("offline-1280.png") });
    await page.setViewportSize(PHONE);

    // the connection returns: the page continues by itself, signed in as before
    await context.setOffline(false);
    await expect(page.getByRole("heading", { name: "You are offline" })).toHaveCount(0, { timeout: 15_000 });
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await apiStatus(page, "/api/v1/me")).toBe("200");
  });

  test("after sign-out nothing of the person is left to open offline", async ({ page, context }) => {
    await signIn(page, "employee");
    await page.goto("/me");
    await expect(page.getByRole("heading", { name: "My HR", level: 1 })).toBeVisible();
    await workerInControl(page);
    await page.getByRole("button", { name: /^Account:/ }).tap();
    await page.getByRole("menuitem", { name: "Sign out" }).tap();
    await expect(page).toHaveURL(/\/login/);

    await context.setOffline(true);
    expect(await apiStatus(page, "/api/v1/me")).toBe("network");
    await page.goto("/me");
    await expect(page.getByRole("heading", { name: "You are offline", level: 1 })).toBeVisible();
    const text = await page.locator("body").innerText();
    expect(text).not.toMatch(/Ayla|Demir|corvane\.example|Annual leave|payslip/i);
    // the device holds the shell and nothing else: no API path in any cache, and no stored page text with a name
    const c = await cached(page);
    expect(allPaths(c).filter((p) => p.startsWith("/api"))).toEqual([]);
    const stored = await page.evaluate(async () => {
      const names = await caches.keys();
      const texts: string[] = [];
      for (const n of names) {
        const cache = await caches.open(n);
        for (const req of await cache.keys()) texts.push(await (await cache.match(req))!.text());
      }
      return texts.join("\n");
    });
    expect(stored).not.toMatch(/Ayla|Demir|ayla\.demir/i);
    await context.setOffline(false);
  });

  test("a write made offline is refused with a clear message and is never sent", async ({ page, context }, testInfo) => {
    await signIn(page, "employee");
    await page.goto("/leave");
    await expect(page.getByRole("heading", { name: "Leave", level: 1 })).toBeVisible();
    await workerInControl(page);
    const writes: string[] = [];
    page.on("response", (r) => {
      if (r.request().method() !== "GET" && r.url().includes("/api/")) writes.push(`${r.request().method()} ${new URL(r.url()).pathname}`);
    });

    await page.getByRole("button", { name: "Request leave" }).tap();
    const dialog = page.getByRole("dialog", { name: "Request leave" });
    await dialog.getByLabel("Type of leave").selectOption("annual");
    await dialog.getByLabel("First day").fill(nextWeekday(9));
    await dialog.getByLabel("Note for your manager (optional)").fill("Offline write check");

    await context.setOffline(true);
    const status = page.getByTestId("connection-status");
    await expect(status.getByText("You are offline")).toBeVisible();
    await expect(status.getByText(/changes can't be saved/i)).toBeVisible();
    const box = await status.getByText("You are offline").locator("xpath=ancestor::div[contains(@class,'shadow-pop')][1]").boundingBox();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(PHONE.width + 0.5);
    await page.waitForTimeout(700);
    await page.screenshot({ path: testInfo.outputPath("banner-390.png") });

    await dialog.getByRole("button", { name: "Send request" }).tap();
    await expect(page.getByText(/can't reach the server/i).first()).toBeVisible();
    await expect(page.getByText("Request sent")).toHaveCount(0);
    expect(writes, "no write got an answer while offline").toEqual([]);

    await context.setOffline(false);
    await expect(status.getByText("Back online")).toBeVisible();
    await expect(status.getByText("Back online")).toHaveCount(0, { timeout: 10_000 }); // it goes away by itself
    expect(writes, "the refused write was not replayed when the connection came back").toEqual([]);
  });

  test("the online/offline indicator on a desktop screen", async ({ page, context }, testInfo) => {
    await signIn(page, "employee");
    await page.goto("/me");
    await expect(page.getByRole("heading", { name: "My HR", level: 1 })).toBeVisible();
    await page.setViewportSize({ width: 1280, height: 800 });
    await context.setOffline(true);
    await expect(page.getByTestId("connection-status").getByText("You are offline")).toBeVisible();
    await page.waitForTimeout(700);
    await page.screenshot({ path: testInfo.outputPath("banner-1280.png") });
    await context.setOffline(false);
  });
});
