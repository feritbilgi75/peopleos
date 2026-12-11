import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { devices, expect, test, type Locator, type Page } from "@playwright/test";
import { apiAs, signIn, toast } from "./helpers";

/**
 * FR-ESS-008: the portal works on a phone. A real phone profile (390 x 844, mobile user agent,
 * touch, coarse pointer) opens every employee self-service page and checks four things on each:
 * no sideways scroll, every visible control is at least 44 x 44 px, and every dialog it opens fits
 * the screen. Then a request is made from start to finish with taps only, the menu is opened and
 * closed by touch and by keyboard, and the installable web app is checked as the server sends it
 * (manifest, icons, theme colour; the dev server registers no service worker). Not a native app and not an offline data mode.
 * Screenshots are not written here (docs/screenshots belongs to the other specs).
 */
// Playwright refuses defaultBrowserType inside a describe group, so it is taken out of the profile.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
const { defaultBrowserType: _browser, ...pixel } = devices["Pixel 7"];
const PHONE = { width: 390, height: 844 };
test.use({ ...pixel, viewport: PHONE, screen: PHONE, hasTouch: true, isMobile: true });

test.describe.configure({ timeout: 90_000 }); // a dev server compiles each page the first time it is opened

async function noSideScroll(page: Page, where: string) {
  // The limit is the phone's width, not window.innerWidth: a phone browser zooms out to fit a page
  // that is too wide, and innerWidth then grows with the page, which would hide the very fault.
  const { width, overflow, wide } = await page.evaluate((limit) => {
    const wide: string[] = [];
    for (const el of document.querySelectorAll("main *, header *")) {
      const r = el.getBoundingClientRect();
      // an element that pokes out of the screen, unless it scrolls inside its own box
      if (r.width > 0 && r.right > limit + 0.5 && !el.closest("[data-scrolls], .overflow-x-auto, .overflow-auto, .sr-only")) {
        wide.push(`${el.tagName.toLowerCase()}.${String(el.getAttribute("class") ?? "").slice(0, 50)} right=${Math.round(r.right)}`);
      }
    }
    return { width: window.innerWidth, overflow: document.documentElement.scrollWidth - limit, wide: wide.slice(0, 5) };
  }, PHONE.width);
  expect(width, `${where}: the browser had to zoom out to fit the page`).toBe(PHONE.width);
  expect(overflow, `${where}: the page scrolls sideways`).toBeLessThanOrEqual(0);
  expect(wide, `${where}: elements wider than the screen`).toEqual([]);
}

/** Visible buttons, links, inputs, selects and tabs inside `scope` that are smaller than 44 x 44 px. */
async function smallControls(page: Page, scope: string): Promise<string[]> {
  return page.evaluate((root) => {
    const out: string[] = [];
    const sel = "button, a[href], input:not([type=hidden]), select, textarea, [role=button], [role=tab], [role=menuitem], [role=checkbox], [role=switch]";
    for (const area of document.querySelectorAll(root)) {
      for (const el of area.querySelectorAll(sel)) {
        if (el.matches('a[href="#main"]')) continue; // the skip link is shown on keyboard focus only
        if (!(el as HTMLElement).checkVisibility({ checkVisibilityCSS: true })) continue;
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        if (r.width < 43.5 || r.height < 43.5) {
          const name = (el.getAttribute("aria-label") ?? el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 30);
          out.push(`${el.tagName.toLowerCase()} "${name}" ${Math.round(r.width)}x${Math.round(r.height)}`);
        }
      }
    }
    return out;
  }, scope);
}

async function bigEnough(page: Page, where: string, scope = "header, main") {
  expect(await smallControls(page, scope), `${where}: controls under 44 x 44 px`).toEqual([]);
}

/** A dialog fits the phone: inside the screen on every side, and its buttons can be reached. */
async function dialogFits(page: Page, dialog: Locator, where: string) {
  await expect(dialog).toBeVisible();
  await page.waitForTimeout(500); // let the opening animation settle
  const box = (await dialog.boundingBox())!;
  expect(box.x, `${where}: left edge`).toBeGreaterThanOrEqual(0);
  expect(box.y, `${where}: top edge`).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width, `${where}: right edge`).toBeLessThanOrEqual(PHONE.width + 0.5);
  expect(box.y + box.height, `${where}: bottom edge`).toBeLessThanOrEqual(PHONE.height + 0.5);
  const sideways = await dialog.evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(sideways, `${where}: the dialog scrolls sideways`).toBeLessThanOrEqual(0);
  expect(await smallControls(page, '[role="dialog"]'), `${where}: dialog controls under 44 x 44 px`).toEqual([]);
}

async function openAndCheck(page: Page, path: string, title: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2 }).first()).toBeVisible().catch(() => undefined);
  await page.waitForTimeout(500); // entrance animation
  await noSideScroll(page, path);
  await bigEnough(page, path);
}

/**
 * The next weekday that is at least `after` days away, as yyyy-mm-dd. The request is for this year,
 * because the seed grants the leave balance of the current year only (the test withdraws it again).
 */
function nextWeekday(after: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + after);
  while (d.getUTCDay() === 0 || d.getUTCDay() === 6) d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}
/** Clears a name or e-mail change that is still waiting, so the test starts clean and leaves the record as it was. */
async function clearPendingNameChange() {
  const ayla = await apiAs("employee");
  const state = (await (await ayla.get("/api/v1/hr/me/profile-changes")).json()) as { pending_change: { id: number } | null };
  await ayla.dispose();
  if (!state.pending_change) return;
  const hr = await apiAs("hr_admin");
  const done = await hr.post(`/api/v1/hr/profile-changes/${state.pending_change.id}/decide`, { decision: "reject", note: "e2e clean-up" });
  expect(done.ok(), "the waiting change was rejected").toBeTruthy();
  await hr.dispose();
}

test.describe("FR-ESS-008: employee self-service on a phone (390 x 844)", () => {
  test("the browser really is a phone: mobile user agent, touch, coarse pointer, 390 px", async ({ page }) => {
    await page.goto("/login");
    const env = await page.evaluate(() => ({
      ua: navigator.userAgent,
      touch: navigator.maxTouchPoints > 0,
      coarse: matchMedia("(pointer: coarse)").matches,
      hover: matchMedia("(hover: none)").matches,
      width: window.innerWidth,
      height: window.innerHeight,
    }));
    expect(env.ua).toMatch(/Android.*Mobile/);
    expect(env.touch).toBe(true);
    expect(env.coarse).toBe(true);
    expect(env.hover).toBe(true);
    expect([env.width, env.height]).toEqual([PHONE.width, PHONE.height]);
    await noSideScroll(page, "/login");
    await bigEnough(page, "/login", "main, form");
  });

  test("every employee page fits the screen: no sideways scroll, controls of 44 x 44 px", async ({ page }) => {
    await signIn(page, "employee");
    for (const [path, title] of [
      ["/me", "My HR"],
      ["/me/profile", "My profile"],
      ["/time", "My time"],
      ["/leave", "Leave"],
      ["/me/payslips", "My payslips"],
      ["/me/documents", "My documents"],
    ] as const) {
      await openAndCheck(page, path, title);
    }
  });

  test("the manager's team page fits the screen", async ({ page }) => {
    await signIn(page, "manager");
    await openAndCheck(page, "/team", "My team");
    await expect(page.getByText("Ayla Demir").first()).toBeVisible();
  });

  test("the name and e-mail change dialog fits the screen and is filled in with the on-screen keyboard", async ({ page }) => {
    await clearPendingNameChange(); // a change left waiting by an earlier run would disable the button
    await signIn(page, "employee");
    await openAndCheck(page, "/me/profile", "My profile");
    const open = page.getByRole("button", { name: "Change name or work email" });
    await expect(open).toBeEnabled();
    await open.tap();
    const dialog = page.getByRole("dialog", { name: "Change name or work email" });
    await dialogFits(page, dialog, "name and e-mail change");
    await dialog.getByLabel("First name").fill("Aylin");
    await dialog.getByRole("button", { name: "Send to HR" }).tap();
    await expect(toast(page, "Change sent to HR")).toBeVisible();
    await expect(dialog).toHaveCount(0);
    await expect(page.locator("main").getByRole("status")).toContainText("Waiting for HR");
    await expect(open).toBeDisabled();
    await noSideScroll(page, "profile after the change");
    await clearPendingNameChange(); // the record is not changed by this test
  });

  test("an employee asks for leave on the phone from start to finish, then withdraws it", async ({ page }) => {
    await signIn(page, "employee");
    await openAndCheck(page, "/leave", "Leave");
    const first = nextWeekday(2);
    const last = nextWeekday(3);
    await page.getByRole("button", { name: "Request leave" }).tap();
    const dialog = page.getByRole("dialog", { name: "Request leave" });
    await dialogFits(page, dialog, "request leave");
    await dialog.getByLabel("Type of leave").selectOption("annual");
    await dialog.getByLabel("First day").fill(first);
    await dialog.getByLabel("Last day (optional)").fill(last);
    await dialog.getByLabel("Note for your manager (optional)").fill("Phone e2e check");
    await dialogFits(page, dialog, "request leave, filled in");
    await dialog.getByRole("button", { name: "Send request" }).tap();
    await expect(toast(page, "Request sent")).toBeVisible();
    await expect(dialog).toHaveCount(0);
    const list = page.getByRole("list", { name: "Your leave requests" });
    await expect(list).toBeVisible();
    await noSideScroll(page, "leave list after sending");
    await bigEnough(page, "leave list after sending");

    // open the request it just made and withdraw it, so the leave balance stays as it was
    await list.getByRole("link").first().tap();
    await expect(page).toHaveURL(/\/requests\/\d+/);
    await noSideScroll(page, "request page");
    await bigEnough(page, "request page");
    await page.getByRole("button", { name: "Cancel request" }).tap();
    const confirm = page.getByRole("dialog", { name: "Cancel this request?" });
    await dialogFits(page, confirm, "cancel request");
    await confirm.getByRole("button", { name: "Cancel request" }).tap();
    await expect(toast(page, "Request cancelled")).toBeVisible();
  });

  test("a payslip opens from the list and its dialog fits the screen", async ({ page }) => {
    await signIn(page, "employee");
    await openAndCheck(page, "/me/payslips", "My payslips");
    const rows = page.getByRole("table").getByRole("button");
    await expect(rows.first()).toBeVisible();
    await rows.first().tap();
    const dialog = page.getByRole("dialog", { name: /^Payslip/ });
    await dialogFits(page, dialog, "payslip");
    await expect(dialog.getByRole("region", { name: "Totals" })).toBeVisible();
    await expect(dialog.getByText(/net/i).first()).toBeVisible();
    await dialog.getByRole("button", { name: "Close" }).tap();
    await expect(dialog).toHaveCount(0);
  });

  test("the document upload dialog fits the screen", async ({ page }) => {
    await signIn(page, "employee");
    await openAndCheck(page, "/me/documents", "My documents");
    await page.getByRole("button", { name: "Upload a document" }).first().tap();
    await dialogFits(page, page.getByRole("dialog", { name: "Upload a document" }), "upload a document");
  });

  test("the menu opens and closes by touch and by keyboard", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/me");
    await expect(page.getByRole("heading", { name: "My HR", level: 1 })).toBeVisible();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    const opener = page.getByRole("button", { name: "Open navigation" });
    // the desktop rail is not on a phone: the only menu is the drawer
    await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(0);

    // touch: open, it fits and holds big targets, the close button shuts it
    await opener.tap();
    await expect(drawer).toBeVisible();
    await page.waitForTimeout(500);
    const box = (await drawer.getByRole("navigation", { name: "Main" }).boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(PHONE.width);
    expect(await smallControls(page, '[role="dialog"][aria-label="Navigation"] nav')).toEqual([]);
    await drawer.getByRole("button", { name: "Close navigation" }).last().tap();
    await expect(drawer).toHaveCount(0);

    // keyboard: Enter opens it and puts focus inside, Escape shuts it, focus is not lost
    await opener.focus();
    await page.keyboard.press("Enter");
    await expect(drawer).toBeVisible();
    await expect(drawer.getByRole("button", { name: "Close navigation" }).last()).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(drawer.locator(":focus")).toHaveCount(1); // focus stays inside the open drawer
    await page.keyboard.press("Escape");
    await expect(drawer).toHaveCount(0);

    // touch on the dimmed area behind the drawer also shuts it
    await opener.tap();
    await expect(drawer).toBeVisible();
    await page.mouse.click(PHONE.width - 8, PHONE.height / 2);
    await expect(drawer).toHaveCount(0);

    // a menu link takes you to the page and shuts the drawer
    await opener.tap();
    await drawer.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "My time", exact: true }).tap();
    await expect(page).toHaveURL(/\/time$/);
    await expect(drawer).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "My time", level: 1 })).toBeVisible();
  });

  test("the account menu and the notifications panel fit the screen", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/me");
    await page.getByRole("button", { name: /^Notifications/ }).tap();
    const panel = page.getByRole("menu").first();
    await expect(panel).toBeVisible();
    let box = (await panel.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(PHONE.width + 0.5);
    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);
    await page.getByRole("button", { name: /^Account:/ }).tap();
    const account = page.getByRole("menu").first();
    await expect(account.getByRole("menuitem", { name: "Sign out" })).toBeVisible();
    box = (await account.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(PHONE.width + 0.5);
    // Poll: the menu pops in at scale .98 (44 px reads as 43.1 px for a moment); a real shortfall still fails once it has settled.
    await expect.poll(() => smallControls(page, '[role="menu"]'), { message: "account menu entries under 44 x 44 px" }).toEqual([]);
  });
});

/**
 * The installable web app, checked the way a phone meets it: as the server sends it, not as the
 * repo files look. The unit test features/me/pwa.test.ts checks the same files on disk.
 */
test.describe("FR-ESS-008: installable web app (PWA)", () => {
  const tokens = readFileSync(fileURLToPath(new URL("../src/styles/tokens.css", import.meta.url)), "utf8");
  const token = (name: string) => new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(tokens)?.[1]?.toLowerCase();

  /** Width and height from the PNG header (IHDR), after checking the 8-byte PNG signature. */
  function pngSize(body: Buffer): { width: number; height: number } | null {
    const signature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
    if (body.length < 24 || !body.subarray(0, 8).equals(signature) || body.subarray(12, 16).toString("ascii") !== "IHDR") return null;
    return { width: body.readUInt32BE(16), height: body.readUInt32BE(20) };
  }

  test("the manifest is linked, valid JSON, standalone, with 192, 512 and maskable icons that are real PNG files", async ({ page, request }) => {
    await page.goto("/login");
    const href = await page.locator('link[rel="manifest"]').getAttribute("href");
    expect(href).toBe("/manifest.webmanifest");
    const res = await request.get(href!);
    expect(res.status()).toBe(200);
    // a missing file would be answered with the app's HTML page, which is not JSON
    const manifest = (await res.json()) as {
      name: string; short_name: string; display: string; start_url: string; scope: string; theme_color: string; background_color: string;
      icons: { src: string; sizes: string; type: string; purpose?: string }[];
    };
    expect(manifest.name).toBe("PeopleOS");
    expect(manifest.short_name).toBeTruthy();
    expect(manifest.display).toBe("standalone");
    expect(manifest.start_url).toBe("/");
    expect(manifest.scope).toBe("/");

    const png = manifest.icons.filter((i) => i.type === "image/png");
    expect(png.map((i) => i.sizes)).toEqual(expect.arrayContaining(["192x192", "512x512"]));
    expect(png.some((i) => i.purpose === "maskable")).toBe(true);
    for (const icon of manifest.icons) {
      const file = await request.get(icon.src);
      expect(file.status(), icon.src).toBe(200);
      expect(file.headers()["content-type"], icon.src).toContain(icon.type === "image/png" ? "image/png" : "image/svg+xml");
      const body = await file.body();
      if (icon.type === "image/png") {
        const size = pngSize(body);
        expect(size, `${icon.src} is a PNG file`).not.toBeNull();
        const [w, h] = icon.sizes.split("x").map(Number);
        expect(size, `${icon.src} has the size the manifest names`).toEqual({ width: w, height: h });
      } else {
        expect(body.toString("utf8"), `${icon.src} is an SVG file`).toContain("<svg");
      }
    }

    // colours: manifest, the page's theme-color tag and the design tokens say the same thing
    const meta = await page.locator('meta[name="theme-color"]').getAttribute("content");
    expect(manifest.theme_color).toBe(token("color-rail"));
    expect(manifest.background_color).toBe(token("color-paper"));
    expect(meta).toBe(manifest.theme_color);
    expect(await page.locator('link[rel="apple-touch-icon"]').getAttribute("href")).toBe("/brand/icon-192.png");
    expect(await page.locator('meta[name="viewport"]').getAttribute("content")).toContain("width=device-width");
  });

  test("the dev server registers no service worker: nothing is stored by the app while developing", async ({ page }) => {
    // The worker is registered by the production build only (src/app/pwa.ts). The worker itself is
    // proved in pwa-offline.spec.ts against the production build. Against `vite preview` this
    // test does not apply: there the worker is meant to be registered.
    test.skip(process.env.PEOPLEOS_E2E_URL?.includes(":4173") === true, "production build: see pwa-offline.spec.ts");
    await signIn(page, "employee");
    await page.goto("/me");
    await expect(page.getByRole("heading", { name: "My HR", level: 1 })).toBeVisible();
    const state = await page.evaluate(async () => ({
      registrations: (await navigator.serviceWorker.getRegistrations()).length,
      controlled: navigator.serviceWorker.controller !== null,
      caches: (await caches.keys()).length,
    }));
    expect(state).toEqual({ registrations: 0, controlled: false, caches: 0 });
  });
});
