import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { IndicatorsPage } from "@/features/analytics/IndicatorsPage";
import { IndicatorPage } from "@/features/analytics/IndicatorPage";
import { failure, renderApp, type Handler } from "@/test/render";
import { breakdown, department, hiddenIndicator, indicator, indicators, months } from "@/test/analyticsFixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HR = ["analytics:read:all", "analytics:cost:read"];
const MANAGER = ["analytics:read:team"];

const headcount = indicator({ key: "headcount", label: "Headcount", value: 240, n: 240, change: 12 });
const turnover = indicator({ key: "turnover_rate", label: "Turnover rate (12 months)", unit: "percent", value: 9.4, n: 240, change: -1.2 });
const goals = indicator({ key: "goal_attainment_rate", label: "Goal attainment (indicator of effort and results)", unit: "percent", proxy: true, value: 71, n: 200, change: 3 });
const cost = indicator({ key: "labour_cost_month", label: "Labour cost per month", unit: "currency", value: 5_200_000, n: 240, change: 120_000 });

const list = (body: unknown, extra: Handler = () => undefined): Handler => (url) => {
  if (url.pathname === "/api/v1/analytics/indicators") return body;
  if (url.pathname === "/api/v1/directory/departments") return [department(1, "Engineering"), department(2, "Legal")];
  return extra(url);
};

const open = (permissions: string[], handler: Handler) =>
  renderApp(<Route path="/analytics" element={<IndicatorsPage />} />, { at: "/analytics", permissions, handler });

describe("workforce indicators", () => {
  it("lists each indicator as a row with its value, change since last year and size", async () => {
    open(HR, list(indicators([headcount, turnover])));
    const rows = await screen.findAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByRole("link", { name: "Headcount" })).toHaveAttribute("href", "/analytics/indicators/headcount");
    expect(rows[0]).toHaveTextContent("240");
    expect(rows[0]).toHaveTextContent("+12 since Oct 25");
    expect(rows[0]).toHaveTextContent("n = 240");
    expect(rows[1]).toHaveTextContent("9.4%");
    expect(rows[1]).toHaveTextContent("−1.2 points since Oct 25");
    expect(screen.getByText(/October 2026, for the whole company/)).toBeInTheDocument();
  });

  it("is a list, not a grid of cards, and rows enter with the shared motion", async () => {
    open(HR, list(indicators([headcount, turnover])));
    const rows = await screen.findAllByRole("listitem");
    expect(rows[0]!.closest("ul")).toHaveAccessibleName("Indicators");
    expect(rows[0]).toHaveClass("enter");
    expect(rows[0]!.closest("ul")!.className).not.toMatch(/grid/);
  });

  it("names a productivity proxy as a proxy", async () => {
    open(HR, list(indicators([goals])));
    expect(await screen.findByRole("link", { name: "Goal attainment (indicator of effort and results)" })).toBeInTheDocument();
    expect(screen.getByText("An indicator of effort and results, not output per person.")).toBeInTheDocument();
  });

  it("writes the hiding message instead of a number when fewer than 5 people are behind a value", async () => {
    open(HR, list(indicators([headcount, hiddenIndicator("turnover_rate", "Turnover rate (12 months)")])));
    const rows = await screen.findAllByRole("listitem");
    expect(within(rows[1]!).getByText("Hidden: fewer than 5 people")).toBeInTheDocument();
    expect(within(rows[0]!).queryByText("Hidden: fewer than 5 people")).toBeNull();
    expect(screen.queryByText("Every value here is hidden")).toBeNull();
  });

  it("says so once when every value is hidden (a manager with a small team)", async () => {
    open(MANAGER, list(indicators([hiddenIndicator("headcount", "Headcount"), hiddenIndicator("fte", "Full-time equivalent")], { kind: "team", department_id: null })));
    expect(await screen.findByText("Every value here is hidden")).toBeInTheDocument();
    expect(screen.getAllByText("Hidden: fewer than 5 people")).toHaveLength(2);
    expect(screen.getByText(/for your reporting tree/)).toBeInTheDocument();
  });

  it("shows pay-based rows only to a role with cost access", async () => {
    open(HR, list(indicators([headcount, cost])));
    expect(await screen.findByRole("link", { name: "Labour cost per month" })).toBeInTheDocument();
    expect(screen.getByText("TRY 5,200,000")).toBeInTheDocument();
    expect(screen.queryByText("Pay-based indicators are not shown for your role.")).toBeNull();
    cleanup();
    open(["analytics:read:all"], list(indicators([headcount, cost])));
    await screen.findByRole("link", { name: "Headcount" });
    expect(screen.queryByRole("link", { name: "Labour cost per month" })).toBeNull();
    expect(screen.getByText("Pay-based indicators are not shown for your role.")).toBeInTheDocument();
  });

  it("offers the department filter only to a role that may read the whole company", async () => {
    open(HR, list(indicators([headcount])));
    expect(await screen.findByLabelText("Department")).toBeInTheDocument();
    cleanup();
    open(MANAGER, list(indicators([headcount])));
    await screen.findByRole("link", { name: "Headcount" });
    expect(screen.queryByLabelText("Department")).toBeNull();
  });

  it("asks the API again with the chosen department and month", async () => {
    const { requested } = open(HR, list(indicators([headcount])));
    await screen.findByRole("link", { name: "Headcount" });
    await userEvent.selectOptions(await screen.findByRole("option", { name: "Engineering" }).then((o) => o.closest("select")!), "1");
    await userEvent.selectOptions(screen.getByLabelText("Month"), "2026-09");
    await vi.waitFor(() => {
      const last = requested.filter((u) => u.pathname === "/api/v1/analytics/indicators").at(-1)!;
      expect(last.searchParams.get("department_id")).toBe("1");
      expect(last.searchParams.get("month")).toBe("2026-09");
    });
    expect(screen.getByRole("link", { name: "Headcount" })).toHaveAttribute("href", "/analytics/indicators/headcount?department_id=1&month=2026-09");
  });

  it("shows a loading state first", async () => {
    open(HR, list(indicators([headcount])));
    expect(await screen.findByRole("status")).toHaveTextContent("Loading indicators");
    await screen.findByRole("link", { name: "Headcount" });
  });

  it("shows an empty state when there is nothing to list", async () => {
    open(HR, list(indicators([])));
    expect(await screen.findByText("No indicators for this view")).toBeInTheDocument();
  });

  it("shows the server's message and a retry when the request fails", async () => {
    open(HR, list(failure(500, "The indicator service is down.")));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The indicator service is down.");
    expect(within(alert).getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows the 403 page, and asks for no data, without permission", async () => {
    const { requested } = open(["directory:read"], list(indicators([headcount])));
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.startsWith("/api/v1/analytics"))).toBe(false);
  });
});

describe("one indicator", () => {
  const trend24 = months(24).map((month, i) => ({ month, value: i === 3 ? null : 200 + i, suppressed: i === 3 }));
  const detail = indicator({ key: "headcount", label: "Headcount", value: 223, n: 223, trend: trend24 });
  const parts = breakdown([
    { department_id: 1, label: "Engineering", value: 60, n: 60, suppressed: false },
    { department_id: 2, label: "Legal", value: null, n: null, suppressed: true },
  ]);
  const show = (permissions: string[], at = "/analytics/indicators/headcount", body: unknown = indicators([detail])) =>
    renderApp(<Route path="/analytics/indicators/:key" element={<IndicatorPage />} />, {
      at, permissions,
      handler: (url) => (url.pathname.endsWith("/breakdown") ? parts : url.pathname === "/api/v1/analytics/indicators" ? body : []),
    });

  it("draws the 24-month trend and the department bars, each with a sentence and a table switch", async () => {
    const { requested } = show(HR);
    expect(await screen.findByRole("heading", { level: 1, name: "Headcount" })).toBeInTheDocument();
    expect(requested.find((u) => u.pathname === "/api/v1/analytics/indicators")!.searchParams.get("trend_months")).toBe("24");
    const figures = await screen.findAllByRole("figure");
    expect(figures).toHaveLength(2);
    expect(within(figures[0]!).getByText(/Headcount went from 200 in November 2024 to 223 in October 2026\. 1 month is hidden\./)).toBeInTheDocument();
    expect(await within(figures[1]!).findByText(/Engineering is at 60\. 1 department is hidden\./)).toBeInTheDocument();
    expect(within(figures[0]!).getByRole("button", { name: "Show as table" })).toBeInTheDocument();
    expect(within(figures[0]!).getByText("People employed on the last day of the month.")).toBeInTheDocument();
  });

  it("shows the same numbers as a table, with the hidden month and department written out", async () => {
    show(HR);
    const figures = await screen.findAllByRole("figure");
    await userEvent.click(within(figures[0]!).getByRole("button", { name: "Show as table" }));
    const table = within(figures[0]!).getByRole("table");
    expect(within(table).getByText("Jan 25")).toBeInTheDocument();
    expect(within(table).getAllByText("Hidden: fewer than 5 people")).toHaveLength(1);
    await userEvent.click(within(figures[1]!).getByRole("button", { name: "Show as table" }));
    expect(within(within(figures[1]!).getByRole("table")).getByText("Hidden: fewer than 5 people")).toBeInTheDocument();
  });

  it("tells a role without cost access that a pay indicator isn't available", async () => {
    show(["analytics:read:all"], "/analytics/indicators/labour_cost_month", indicators([detail]));
    expect(await screen.findByText("This indicator isn't available")).toBeInTheDocument();
  });

  it("shows an error with a retry when the trend can't load", async () => {
    show(HR, "/analytics/indicators/headcount", failure(500, "No numbers today."));
    expect(await screen.findByRole("alert")).toHaveTextContent("No numbers today.");
  });

  it("shows the 403 page without permission", async () => {
    show([]);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
  });
});
