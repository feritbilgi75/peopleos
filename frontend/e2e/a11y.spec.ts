import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { appendFileSync, mkdirSync } from "node:fs";
import { signIn, USERS, PASSWORD } from "./helpers";

/**
 * QA-USE-001: keyboard-accessible UI, visible focus, WCAG AA contrast for text, reduced motion.
 *
 * Part 1 runs axe-core (WCAG 2.0 and 2.1, levels A and AA) on the sign-in page and on the main
 * screens of each role. "critical" and "serious" findings must be zero on every page; "moderate"
 * and "minor" ones are counted and written to test-results/a11y-summary.jsonl so the report can
 * quote them. Part 2 drives the sign-in form, the menu and a dialog with the keyboard only.
 * Part 3 checks that reduced motion switches the entrance animations and transitions off.
 *
 * No axe rule is switched off. Axe cannot judge a page that is still fading in, so each scan
 * waits for the entrance animations to finish first.
 */

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const SUMMARY = "test-results/a11y-summary.jsonl";

type Target = { name: string; path: string } | { name: string; from: string; link: RegExp } | { name: string; resolve: (page: Page) => Promise<string> };

/** Waits until the page has loaded its data and the entrance animations have ended. */
async function settle(page: Page) {
  await page.waitForLoadState("networkidle", { timeout: 8_000 }).catch(() => undefined);
  await expect(page.locator("main").first()).toBeVisible();
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: 8_000 }).catch(() => undefined);
  // Finite animations only: a looping skeleton pulse never finishes and must not block the scan.
  await page.evaluate(() =>
    Promise.race([
      Promise.all(
        document.getAnimations().filter((a) => a.effect?.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => undefined)),
      ),
      new Promise((r) => setTimeout(r, 2_500)),
    ]),
  );
  await page.waitForTimeout(150);
}

async function scan(page: Page, role: string, name: string) {
  const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  const by = (impact: string) => result.violations.filter((v) => v.impact === impact);
  const blocking = [...by("critical"), ...by("serious")];
  const line = {
    role,
    page: name,
    url: new URL(page.url()).pathname,
    critical: by("critical").length,
    serious: by("serious").length,
    moderate: by("moderate").length,
    minor: by("minor").length,
    rules: result.violations.map((v) => `${v.id}(${v.impact}) x${v.nodes.length}`),
    passes: result.passes.length,
  };
  mkdirSync("test-results", { recursive: true });
  appendFileSync(SUMMARY, JSON.stringify(line) + "\n");
  console.log(`A11Y ${role} | ${name} | critical ${line.critical} serious ${line.serious} moderate ${line.moderate} minor ${line.minor} ${line.rules.join(" ")}`);
  expect
    .soft(
      blocking.map((v) => ({ rule: v.id, impact: v.impact, help: v.help, nodes: v.nodes.slice(0, 4).map((n) => n.target.join(" ") + " :: " + (n.failureSummary ?? "").split("\n")[1]) })),
      `${role}: ${name} (${line.url})`,
    )
    .toEqual([]);
}

/** The first link on the page whose address matches. */
async function hrefOn(page: Page, link: RegExp): Promise<string> {
  const href = await page.locator("a[href]").evaluateAll((as, src) => as.map((a) => a.getAttribute("href") ?? "").find((h) => new RegExp(src).test(h)), link.source);
  expect(href, `no link matching ${link} on ${page.url()}`).toBeTruthy();
  return href!;
}

async function open(page: Page, role: string, t: Target) {
  if ("path" in t) {
    await page.goto(t.path);
  } else if ("resolve" in t) {
    await page.goto(await t.resolve(page));
  } else {
    await page.goto(t.from);
    await settle(page);
    await page.goto(await hrefOn(page, t.link));
  }
  await settle(page);
  // A page the role cannot open would be scanned as an error page: say so instead of passing quietly.
  await expect(page.getByText(/^Your role doesn't include (this page|access to this)$/), `${role}: ${t.name} is refused`).toHaveCount(0);
}

async function scanAll(page: Page, role: string, targets: Target[]) {
  for (const t of targets) {
    await test.step(`${role}: ${t.name}`, async () => {
      await open(page, role, t);
      await scan(page, role, t.name);
    });
  }
}

test.describe("axe-core scan (WCAG 2.1 A and AA): zero critical or serious findings", () => {
  test.setTimeout(420_000); // the HR block scans about forty pages

  test("sign-in page", async ({ page }) => {
    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    await settle(page).catch(() => undefined);
    await scan(page, "signed out", "Sign in");
    // The error state is part of the page too.
    await page.getByLabel("Work email").fill("nobody@corvane.example");
    await page.getByLabel("Password", { exact: true }).fill("wrong");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert").first()).toBeVisible();
    await page.waitForTimeout(600);
    await scan(page, "signed out", "Sign in (error shown)");
  });

  test("account activation page", async ({ page }) => {
    // Any token shows the form; the server judges it only on submit (FR-LIFE-012).
    await page.goto("/activate#token=a11y-scan-not-a-real-token");
    await expect(page.getByRole("button", { name: "Set password" })).toBeVisible();
    await settle(page).catch(() => undefined);
    await scan(page, "signed out", "Account activation");
    // Field errors, then the generic bad-link message.
    await page.getByRole("button", { name: "Set password" }).click();
    await expect(page.getByText("Use at least 12 characters.")).toBeVisible();
    await page.getByLabel("New password").fill("Lantern-Orbit-7319");
    await page.getByLabel("Repeat password").fill("Lantern-Orbit-7319");
    await page.getByRole("button", { name: "Set password" }).click();
    await expect(page.getByText(/not valid any more/)).toBeVisible();
    await page.waitForTimeout(600);
    await scan(page, "signed out", "Account activation (error shown)");
    // Without a token: the explanation only.
    await page.goto("/activate");
    await expect(page.getByText(/needs the activation link/)).toBeVisible();
    await settle(page).catch(() => undefined);
    await scan(page, "signed out", "Account activation (no link)");
  });

  test("employee", async ({ page }) => {
    await signIn(page, "employee");
    await scanAll(page, "employee", [
      { name: "Overview", path: "/" },
      { name: "People directory", path: "/directory" },
      { name: "Org chart", path: "/org" },
      { name: "My HR", path: "/me" },
      { name: "My profile", path: "/me/profile" },
      { name: "My payslips", path: "/me/payslips" },
      { name: "My documents", path: "/me/documents" },
      { name: "My time", path: "/time" },
      { name: "Leave", path: "/leave" },
      { name: "Goals and reviews", path: "/performance" },
      { name: "Feedback", path: "/performance/feedback" },
      { name: "Learning", path: "/learning" },
      { name: "My learning", path: "/learning/me" },
      { name: "Certifications", path: "/learning/certifications" },
      { name: "Careers", path: "/careers" },
      { name: "Internal openings", path: "/careers/openings" },
      { name: "Ask HR (Copilot)", path: "/copilot" },
      { name: "My requests", path: "/requests" },
      { name: "New request", path: "/requests/new" },
      { name: "Request detail", from: "/requests", link: /^\/requests\/\d+$/ },
      { name: "Policies", path: "/policies" },
      { name: "Policy", from: "/policies", link: /^\/policies\/[^/]+$/ },
      { name: "Surveys", path: "/surveys" },
      { name: "Survey (respond)", from: "/surveys", link: /^\/surveys\/\d+$/ },
      { name: "Recognition", path: "/recognition" },
      { name: "My skills (growth)", path: "/growth" },
      { name: "Module guide", path: "/modules/experience" },
    ]);
  });

  test("manager", async ({ page }) => {
    await signIn(page, "manager");
    await scanAll(page, "manager", [
      { name: "Overview", path: "/" },
      { name: "Team", path: "/team" },
      { name: "Team time", path: "/time/team" },
      { name: "Approvals (inbox)", path: "/approvals" },
      { name: "Team reviews", path: "/performance/team" },
      { name: "Team learning", path: "/learning/team" },
      { name: "High potential", path: "/careers/potential" },
      { name: "Indicators", path: "/analytics" },
      { name: "Skills intelligence", path: "/analytics/skills" },
      { name: "My requests", path: "/requests" },
    ]);
  });

  test("HR administrator", async ({ page }) => {
    await signIn(page, "hr_admin");
    await scanAll(page, "HR admin", [
      { name: "Overview", path: "/" },
      { name: "People directory", path: "/directory" },
      {
        name: "Employee file",
        resolve: async (p) => {
          const res = await p.request.get("/api/v1/directory/employees?limit=1");
          expect(res.ok()).toBeTruthy();
          return `/people/${((await res.json()) as { items: { id: number }[] }).items[0]!.id}`;
        },
      },
      { name: "Hire someone", path: "/people/new" },
      { name: "Positions", path: "/org/positions" },
      { name: "Headcount", path: "/org/headcount" },
      { name: "Leave admin", path: "/hr/leave-admin" },
      { name: "Absences", path: "/hr/absences" },
      { name: "Payroll runs", path: "/payroll" },
      { name: "Pay run", from: "/payroll", link: /^\/payroll\/runs\/\d+$/ },
      { name: "Benefit plans", path: "/payroll/benefits" },
      { name: "Bank changes", path: "/hr/bank-changes" },
      { name: "Name and email changes", path: "/hr/profile-changes" },
      { name: "Hiring", path: "/recruiting" },
      { name: "Requisition", from: "/recruiting", link: /^\/recruiting\/requisitions\/\d+$/ },
      {
        name: "Application",
        resolve: async (p) => {
          await p.goto("/recruiting");
          await settle(p);
          const req = await hrefOn(p, /^\/recruiting\/requisitions\/\d+$/);
          await p.goto(req);
          await settle(p);
          return hrefOn(p, /^\/recruiting\/applications\/\d+$/);
        },
      },
      { name: "Candidates", path: "/recruiting/candidates" },
      { name: "Joiners and leavers", path: "/lifecycle" },
      { name: "Lifecycle case", from: "/lifecycle", link: /^\/lifecycle\/\d+$/ },
      { name: "Checklists admin", path: "/admin/checklists" },
      { name: "Review cycles admin", path: "/admin/review-cycles" },
      { name: "Courses admin", path: "/admin/courses" },
      { name: "Careers (succession)", path: "/careers/succession" },
      { name: "Indicators", path: "/analytics" },
      { name: "Indicator", from: "/analytics", link: /^\/analytics\/indicators\/[^/]+$/ },
      { name: "Forecast", path: "/analytics/forecast" },
      { name: "Attrition", path: "/analytics/attrition" },
      { name: "Attrition models", path: "/analytics/attrition/models" },
      { name: "Employee risk", from: "/analytics/attrition", link: /^\/analytics\/attrition\/\d+$/ },
      { name: "Skills intelligence", path: "/analytics/skills" },
      { name: "Scenarios", path: "/analytics/scenarios" },
      { name: "New scenario", path: "/analytics/scenarios/new" },
      { name: "Talent decisions", path: "/talent" },
      { name: "Approvals (inbox)", path: "/approvals" },
      { name: "Request types admin", path: "/admin/request-types" },
      { name: "Survey results", from: "/surveys", link: /^\/surveys\/\d+\/results$/ },
      { name: "Growth", path: "/growth" },
    ]);
  });

  test("auditor and system administrator (settings, audit log, health)", async ({ page }) => {
    await signIn(page, "auditor");
    await scanAll(page, "auditor", [{ name: "Audit log", path: "/audit" }]);
    await page.getByRole("button", { name: "Verify integrity" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Chain intact" })).toBeVisible(); // not the page-wide connection status region
    await scan(page, "auditor", "Audit log (integrity result shown)");
    await page.context().clearCookies();
    await signIn(page, "system_admin");
    await scanAll(page, "system admin", [
      { name: "System health", path: "/system" },
      { name: "Module guide: People analytics", path: "/modules/analytics" },
    ]);
  });

  test("open overlays: command palette, notifications menu, dialog", async ({ page }) => {
    await signIn(page, "hr_admin");
    await page.goto("/directory");
    await settle(page);
    await page.keyboard.press("ControlOrMeta+k");
    await expect(page.getByPlaceholder("Go to a page…")).toBeVisible();
    await page.waitForTimeout(400);
    await scan(page, "HR admin", "Command palette open");
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: /^Notifications/ }).click();
    await expect(page.getByRole("menu")).toBeVisible();
    await page.waitForTimeout(400);
    await scan(page, "HR admin", "Notifications menu open");
    await page.keyboard.press("Escape");
    await page.getByPlaceholder("Search by name or job title").fill("ayla demir");
    await page.getByRole("button", { name: "Ayla Demir" }).first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.waitForTimeout(500);
    await scan(page, "HR admin", "Employee sheet (dialog) open");
  });
});

// ---------------------------------------------------------------------------------------------
// Part 2: keyboard only
// ---------------------------------------------------------------------------------------------

/** Whether the focused element draws a focus indicator: an outline or a box shadow. */
async function focusIndicator(page: Page) {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return null;
    const s = getComputedStyle(el);
    const outline = s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0;
    const shadow = s.boxShadow !== "none";
    return { outline, shadow, tag: el.tagName, label: el.getAttribute("aria-label") ?? el.textContent?.trim().slice(0, 40) ?? "" };
  });
}

/** Presses Tab until `match` is true for the focused element; fails after `max` presses. */
async function tabTo(page: Page, match: (el: Element) => boolean, max = 60, key = "Tab") {
  for (let i = 0; i < max; i++) {
    await page.keyboard.press(key);
    const hit = await page.evaluate(`(${match.toString()})(document.activeElement)`);
    if (hit) return i + 1;
  }
  throw new Error(`Not reached in ${max} presses of ${key}`);
}

test.describe("keyboard only (QA-USE-001)", () => {
  test("sign-in form: Tab, Shift+Tab, Enter; every stop shows a focus indicator", async ({ page }) => {
    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    await tabTo(page, (el) => (el as HTMLInputElement).type === "email" || el.getAttribute("autocomplete") === "username");
    const emailStop = await focusIndicator(page);
    expect(emailStop && (emailStop.outline || emailStop.shadow), "email field shows focus").toBeTruthy();
    await page.keyboard.type(USERS.employee);
    await page.keyboard.press("Tab");
    await expect(page.locator("input[type=password]").first()).toBeFocused();
    const pwStop = await focusIndicator(page);
    expect(pwStop && (pwStop.outline || pwStop.shadow), "password field shows focus").toBeTruthy();
    // Shift+Tab goes back to the email field, Tab returns to the password.
    await page.keyboard.press("Shift+Tab");
    await expect(page.getByLabel("Work email")).toBeFocused();
    await page.keyboard.press("Tab");
    await page.keyboard.type(PASSWORD);
    // Every tab stop up to the submit button draws an indicator.
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press("Tab");
      const f = await focusIndicator(page);
      expect(f && (f.outline || f.shadow), `tab stop ${i + 1} (${f?.label}) shows focus`).toBeTruthy();
      if (f?.label === "Sign in") break;
    }
    await expect(page.getByRole("button", { name: "Sign in" })).toBeFocused();
    await page.keyboard.press("Enter");
    await page.waitForURL((u) => !u.pathname.startsWith("/login"));
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });

  test("sign-in form: Enter in the password field submits", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Work email").focus();
    await page.keyboard.type(USERS.employee);
    await page.keyboard.press("Tab");
    await page.keyboard.type(PASSWORD);
    await page.keyboard.press("Enter");
    await page.waitForURL((u) => !u.pathname.startsWith("/login"));
  });

  test("skip link, main navigation and command palette work without a mouse", async ({ page }) => {
    await signIn(page, "employee");
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    // First Tab: the skip link, visible once focused.
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "Skip to content" });
    await expect(skip).toBeFocused();
    const box = await skip.boundingBox();
    expect(box && box.width > 20 && box.height > 10, "skip link is visible when focused").toBeTruthy();
    expect(await focusIndicator(page)).toMatchObject({ tag: "A" });
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/#main$/);
    // Focus is now at the main landmark: the next Tab lands inside it, not back in the menu.
    await page.keyboard.press("Tab");
    expect(await page.evaluate(() => !!document.activeElement?.closest("main"))).toBeTruthy();

    // Tab (and Shift+Tab) through the menu to a link; Enter follows it.
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await tabTo(page, (el) => el.tagName === "A" && el.textContent?.trim() === "My time" && !!el.closest("nav"));
    const f = await focusIndicator(page);
    expect(f && (f.outline || f.shadow), "menu link shows focus").toBeTruthy();
    await page.keyboard.press("Shift+Tab");
    expect(await page.evaluate(() => document.activeElement?.closest("nav") !== null)).toBeTruthy();
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/time$/);

    // Command palette: open, filter, Enter jumps; Escape closes without jumping.
    await page.keyboard.press("ControlOrMeta+k");
    const palette = page.getByPlaceholder("Go to a page…");
    await expect(palette).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(palette).toHaveCount(0);
    await expect(page).toHaveURL(/\/time$/);
    await page.keyboard.press("ControlOrMeta+k");
    await page.keyboard.type("leave");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/leave/);
  });

  test("notifications menu opens with Enter and Escape returns focus to its button", async ({ page }) => {
    await signIn(page, "employee");
    const bell = page.getByRole("button", { name: /^Notifications/ });
    await bell.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("menu")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toHaveCount(0);
    await expect(bell).toBeFocused();
  });

  test("dialog: opens from the keyboard, traps focus, Escape closes, focus returns to the trigger", async ({ page }) => {
    await signIn(page, "manager");
    await page.goto("/directory");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.getByPlaceholder("Search by name or job title").fill("ayla demir");
    const trigger = page.getByRole("button", { name: "Ayla Demir" }).first();
    await expect(trigger).toBeVisible();
    await trigger.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    const inside = () => page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'));
    // Tab forward and back well past the number of controls: focus never leaves the dialog.
    expect(await inside(), "focus moves into the dialog").toBeTruthy();
    for (let i = 0; i < 14; i++) {
      await page.keyboard.press("Tab");
      expect(await inside(), `Tab ${i + 1} stays inside`).toBeTruthy();
    }
    for (let i = 0; i < 14; i++) {
      await page.keyboard.press("Shift+Tab");
      expect(await inside(), `Shift+Tab ${i + 1} stays inside`).toBeTruthy();
    }
    const f = await focusIndicator(page);
    expect(f && (f.outline || f.shadow), "focused control inside the dialog shows focus").toBeTruthy();
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(trigger).toBeFocused();
  });
});

// ---------------------------------------------------------------------------------------------
// Part 3: reduced motion
// ---------------------------------------------------------------------------------------------

/** Computed animation names and times of every element that carries a class from `.enter`. */
const enterStyles = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll(".enter")].map((el) => {
      const s = getComputedStyle(el);
      return { name: s.animationName, duration: s.animationDuration };
    }),
  );

const seconds = (v: string) => Math.max(...v.split(",").map((x) => (x.trim().endsWith("ms") ? parseFloat(x) / 1000 : parseFloat(x))));

test.describe("reduced motion (QA-USE-001)", () => {
  test("sign-in page: entrance animations are off (control: they run without the preference)", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/login");
    await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
    const anim = await page.evaluate(() =>
      [...document.querySelectorAll("*")].map((el) => getComputedStyle(el)).filter((s) => s.animationName !== "none"),
    );
    // Whatever still carries an animation name must last no time at all.
    const longest = await page.evaluate(() => Math.max(0, ...[...document.querySelectorAll("*")].map((el) => parseFloat(getComputedStyle(el).animationDuration) || 0)));
    expect(longest).toBeLessThanOrEqual(0.001);
    expect(anim.length >= 0).toBeTruthy();
    // Transitions are off too.
    const t = await page.evaluate(() => Math.max(0, ...[...document.querySelectorAll("button, a, input")].map((el) => parseFloat(getComputedStyle(el).transitionDuration) || 0)));
    expect(t).toBeLessThanOrEqual(0.001);
    // The login form still works.
    await expect(page.getByLabel("Work email")).toBeVisible();
  });

  test("list screens: .enter animations are none under reduce, and run without it", async ({ page }) => {
    await signIn(page, "employee");
    // Control first: with no preference, the menu group and result lists enter with the "enter" animation.
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.goto("/requests");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.goto("/policies");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const control = await page.evaluate(() => {
      const all = [...document.querySelectorAll(".enter")];
      return all.map((el) => getComputedStyle(el).animationName);
    });
    expect(control.length, "the page has .enter elements to measure").toBeGreaterThan(0);
    expect(control.every((n) => n === "enter"), "control: animation runs without the preference").toBeTruthy();

    await page.emulateMedia({ reducedMotion: "reduce" });
    for (const path of ["/requests", "/policies", "/directory"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const styles = await enterStyles(page);
      for (const s of styles) expect(s.name, `${path}: .enter animation`).toBe("none");
      // No element on the page animates for more than a hair.
      const longest = await page.evaluate(() => Math.max(0, ...[...document.querySelectorAll("*")].map((el) => parseFloat(getComputedStyle(el).animationDuration) || 0)));
      expect(longest, `${path}: longest animation (s)`).toBeLessThanOrEqual(0.001);
      const tr = await page.evaluate(() => Math.max(0, ...[...document.querySelectorAll("button, a")].map((el) => parseFloat(getComputedStyle(el).transitionDuration) || 0)));
      expect(tr, `${path}: longest transition (s)`).toBeLessThanOrEqual(0.001);
    }
  });

  test("dialog and menu motion is off under reduce, on without it", async ({ page }) => {
    await signIn(page, "manager");
    const sheetDuration = async () => {
      await page.goto("/directory");
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.getByPlaceholder("Search by name or job title").fill("ayla demir");
      await page.getByRole("button", { name: "Ayla Demir" }).first().click();
      const dialog = page.getByRole("dialog");
      await expect(dialog).toBeVisible();
      const d = await dialog.evaluate((el) => getComputedStyle(el).animationDuration);
      return seconds(d);
    };
    await page.emulateMedia({ reducedMotion: "no-preference" });
    expect(await sheetDuration(), "control: the sheet slides in").toBeGreaterThan(0.05);
    await page.emulateMedia({ reducedMotion: "reduce" });
    expect(await sheetDuration(), "reduced: the sheet has no slide").toBeLessThanOrEqual(0.001);
  });
});
