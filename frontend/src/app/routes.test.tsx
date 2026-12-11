import { isValidElement, type ReactElement } from "react";
import { describe, expect, it } from "vitest";
import { matchPath, type RouteObject } from "react-router";
import type { Permission } from "./auth";
import { NOT_FOUND_LABEL, PAGES, locate } from "./breadcrumbs";
import { NAV, type NavItem } from "./navigation";
import { RequirePermission, routes } from "./router";

/**
 * Every route, the permission clauses that guard it (one clause per nested guard, each an
 * "any of" list) and where a user can find it. Added routes fail here until they have a
 * name for the breadcrumb and a way in from the menu or from another page.
 */
interface Flat { path: string; clauses: Permission[][] }

function walk(list: RouteObject[], base: string, clauses: Permission[][], out: Flat[]) {
  for (const r of list) {
    const el = r.element;
    const here = isValidElement(el) && el.type === RequirePermission
      ? [...clauses, [(el as ReactElement<{ permission: Permission | Permission[] }>).props.permission].flat()]
      : clauses;
    const path = r.path ? (r.path.startsWith("/") ? r.path : `${base === "/" ? "" : base}/${r.path}`) : base;
    if (r.children) walk(r.children, path, here, out);
    else if (r.path || r.index) out.push({ path: r.index ? "/" : path, clauses: here });
  }
}

const flat: Flat[] = [];
walk(routes, "/", [], flat);
// Signed-out pages (sign in, account activation) sit outside the app shell: no breadcrumb, no menu.
const PUBLIC = new Set(["/login", "/activate"]);
const pages = flat.filter((r) => !PUBLIC.has(r.path) && !r.path.endsWith("*"));
const items: NavItem[] = NAV.flatMap((g) => g.items);

const sources = import.meta.glob<string>("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
// The route table, the menu and the breadcrumb names are not "a page that links": leave them and test helpers out.
const SKIP = /(\.test\.|\/test\/|testData|testHarness|(^|\/)(api\.gen|router|navigation|breadcrumbs)\.tsx?$)/;
const code = Object.entries(sources).filter(([file]) => !SKIP.test(file)).map(([, text]) => text);

/** A string in some page's source that sends the user to this route (a param may be a template slot). */
function linkedFrom(route: string): boolean {
  const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const body = route.split("/").map((seg) => (seg.startsWith(":") ? "\\$\\{[^}]+\\}" : escape(seg))).join("/");
  const re = new RegExp(`["'\`]${body}(?:["'\`?#]|\\$\\{)`);
  return code.some((text) => re.test(text));
}

const concrete = (route: string) => route.replace(/:[A-Za-z]+/g, (m) => (m === ":key" ? "core-hr" : "1"));
const sorted = (clauses: Permission[][]) => JSON.stringify(clauses.map((c) => [...c].sort()).sort());

describe("route table", () => {
  it("found the routes it is meant to check", () => {
    expect(pages.length).toBeGreaterThan(70);
    expect(pages.map((p) => p.path)).toEqual(expect.arrayContaining(["/", "/people/:id", "/analytics/scenarios/:id", "/time/team"]));
  });

  it("gives every route a name for the breadcrumb", () => {
    const unnamed = pages.filter((p) => locate(concrete(p.path)).label === NOT_FOUND_LABEL).map((p) => p.path);
    expect(unnamed).toEqual([]);
    expect(locate("/no/such/page").label).toBe(NOT_FOUND_LABEL);
  });

  it("does not let one named page shadow another", () => {
    for (const page of PAGES) {
      const first = PAGES.find((p) => matchPath({ path: p.path, end: true }, concrete(page.path)));
      expect(first?.path).toBe(page.path);
    }
    expect(locate("/people/new").label).toBe("Hire someone");
    expect(locate("/people/12").label).toBe("Employee file");
    expect(locate("/analytics/scenarios/compare").label).toBe("Compare");
    expect(locate("/analytics/scenarios/7").label).toBe("Scenario");
    expect(locate("/analytics/attrition/models").label).toBe("Models");
    expect(locate("/payroll/runs/3/report").label).toBe("Statutory report");
  });

  it("names only routes that exist", () => {
    const real = new Set(pages.map((p) => p.path));
    expect(PAGES.map((p) => p.path).filter((p) => !real.has(p))).toEqual([]);
    expect(items.map((i) => i.to).filter((to) => !real.has(to) && !real.has(to.replace(/\/[^/]+$/, "/:key")))).toEqual([]);
  });

  it("can be reached: from the menu or from a link on another page", () => {
    const inMenu = new Set(items.map((i) => i.to));
    const stranded = pages.map((p) => p.path).filter((path) => !inMenu.has(path) && !linkedFrom(path));
    expect(stranded).toEqual([]);
  });

  it("shows a menu entry only to people the route lets in", () => {
    const wrong: string[] = [];
    for (const item of items) {
      const route = pages.find((p) => p.path === item.to);
      if (!route) continue; // /modules/:key entries
      const clauses: Permission[][] = [];
      if (item.permission) clauses.push([item.permission].flat());
      if (item.and) clauses.push([item.and]);
      if (sorted(clauses) !== sorted(route.clauses)) wrong.push(`${item.to}: menu ${sorted(clauses)}, route ${sorted(route.clauses)}`);
    }
    expect(wrong).toEqual([]);
  });

  it("keeps the menu and the breadcrumb in step on names", () => {
    for (const item of items) expect(locate(item.to).label).toBe(item.label);
  });
});
