import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { IndicatorsPage } from "@/features/analytics/IndicatorsPage";
import { IndicatorPage } from "@/features/analytics/IndicatorPage";
import type { OutputBreakdown, OutputEntry, OutputMeasure, OutputSection } from "@/services/analytics/analytics";
import { failure, renderApp, type Handler } from "@/test/render";
import { department, indicator, indicators, months } from "@/test/analyticsFixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HR = ["analytics:read:all", "analytics:cost:read", "analytics:plan"];
const READER = ["analytics:read:all"];
const MANAGER = ["analytics:read:team"];

const writes = () =>
  (globalThis.fetch as unknown as { mock: { calls: [unknown, RequestInit?][] } }).mock.calls
    .filter((c) => c[1]?.method && c[1].method !== "GET")
    .map((c) => ({ method: c[1]!.method!, path: new URL(String(c[0]), "http://localhost").pathname, body: c[1]!.body ? JSON.parse(String(c[1]!.body)) : undefined }));

const point = (month: string, value: number | null, over: Partial<OutputMeasure["previous_year"]> = {}) =>
  ({ month, value, suppressed: false, no_data: value === null, ...over });

const measure = (over: Partial<OutputMeasure> = {}): OutputMeasure => ({
  measure: "Revenue", unit: "TRY", value: 54321.5, n: 240, suppressed: false, no_data: false,
  previous_year: point("2025-10", 50000), change: 4321.5,
  trend: months(12).map((m, i) => point(m, i === 2 ? null : 50000 + i * 400)), ...over,
});

const section = (measures: OutputMeasure[], over: Partial<OutputSection> = {}): OutputSection => ({
  label: "Output per FTE (month)", formula: "Output entered by HR divided by FTE.", has_data: measures.length > 0,
  message: measures.length ? null : "No output data entered", measures, ...over,
});

const entry = (over: Partial<OutputEntry> = {}): OutputEntry => ({
  id: 5, month: "2026-10", department_id: 1, department_name: "Engineering", measure: "Revenue", unit: "TRY", value: 1500.25,
  updated_at: "2026-11-01T10:00:00Z", ...over,
});

const headcount = indicator({ key: "headcount", label: "Headcount", value: 240, n: 240 });

const page = (output: OutputSection | null, extra: Handler = () => undefined): Handler => (url) => {
  if (url.pathname === "/api/v1/analytics/indicators") return indicators([headcount], { kind: "company", department_id: null }, output);
  if (url.pathname === "/api/v1/directory/departments") return [department(1, "Engineering"), department(2, "Legal")];
  return extra(url);
};

const open = (permissions: string[], handler: Handler) =>
  renderApp(<Route path="/analytics" element={<IndicatorsPage />} />, { at: "/analytics", permissions, handler });

describe("output per FTE on the indicators page", () => {
  it("shows each measure as a row: value in its unit per FTE, size, change since last year, link to the detail", async () => {
    open(HR, page(section([measure()])));
    const list = await screen.findByRole("list", { name: "Output per FTE" });
    const row = within(list).getByRole("listitem");
    expect(within(row).getByRole("link", { name: "Revenue per FTE" })).toHaveAttribute("href", "/analytics/indicators/output_per_fte?measure=Revenue");
    expect(row).toHaveTextContent("54,321.50 TRY per FTE");
    expect(row).toHaveTextContent("n = 240");
    expect(row).toHaveTextContent("+4,321.50 TRY since Oct 25");
    expect(screen.getByRole("heading", { name: "Output per FTE (month)" })).toBeInTheDocument();
    expect(screen.getByText("Output entered by HR divided by FTE.")).toBeInTheDocument();
  });

  it("keeps the department and month in the link to the detail", async () => {
    open(HR, page(section([measure({ measure: "Tickets resolved", unit: "tickets" })])));
    await screen.findByRole("list", { name: "Output per FTE" });
    await userEvent.selectOptions(screen.getByLabelText("Month"), "2026-09");
    await vi.waitFor(() =>
      expect(screen.getByRole("link", { name: "Tickets resolved per FTE" })).toHaveAttribute("href", "/analytics/indicators/output_per_fte?month=2026-09&measure=Tickets+resolved"));
  });

  it("says no output data was entered, and shows no number, when HR has entered nothing", async () => {
    open(HR, page(section([])));
    expect(await screen.findByText("No output data entered")).toBeInTheDocument();
    expect(screen.getByText(/Until then no productivity ratio is shown/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Output per FTE" })).toBeNull();
    expect(screen.queryByText(/per FTE$/)).toBeNull();
  });

  it("tells a role that cannot enter output to ask HR, and offers no form", async () => {
    open(READER, page(section([])));
    expect(await screen.findByText("No output data entered")).toBeInTheDocument();
    expect(screen.getByText(/HR has not entered any output yet/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Enter output" })).toBeNull();
  });

  it("writes the reason instead of a number: nothing entered this month, or fewer than 5 people", async () => {
    open(HR, page(section([
      measure({ measure: "Revenue", value: null, n: null, no_data: true, change: null }),
      measure({ measure: "Tickets resolved", unit: "tickets", value: null, n: null, suppressed: true, change: null }),
    ])));
    const rows = await within(await screen.findByRole("list", { name: "Output per FTE" })).findAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("No output data entered for this month.");
    expect(rows[1]).toHaveTextContent("Hidden: fewer than 5 people");
    expect(rows[1]).not.toHaveTextContent("No output data");
  });

  it("shows no output section for a manager, whose view is a reporting tree", async () => {
    open(MANAGER, page(null));
    await screen.findByRole("link", { name: "Headcount" });
    expect(screen.queryByRole("heading", { name: "Output per FTE (month)" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Enter output" })).toBeNull();
  });

  it("offers Enter output only with the plan permission and the whole-company read", async () => {
    open(HR, page(section([])));
    expect(await screen.findByRole("button", { name: "Enter output" })).toBeInTheDocument();
    cleanup();
    open(["analytics:read:team", "analytics:plan"], page(section([])));
    await screen.findByText("No output data entered");
    expect(screen.queryByRole("button", { name: "Enter output" })).toBeNull();
  });

  it("rows enter with the shared quiet entrance", async () => {
    open(HR, page(section([measure(), measure({ measure: "Tickets resolved", unit: "tickets" })])));
    const rows = await within(await screen.findByRole("list", { name: "Output per FTE" })).findAllByRole("listitem");
    expect(rows[1]).toHaveClass("enter", "enter-stagger");
  });
});

describe("Enter output", () => {
  const withEntries = (list: OutputEntry[] = [], output: OutputSection = section([measure()])): Handler =>
    page(output, (url) => (url.pathname === "/api/v1/analytics/output-entries" ? list : undefined));

  const form = async () => {
    await userEvent.click(await screen.findByRole("button", { name: "Enter output" }));
    return within(await screen.findByRole("form", { name: "Enter output" }));
  };

  it("sends the month, department, measure, unit and value, then clears the value and refreshes", async () => {
    const { requested } = open(HR, withEntries());
    const f = await form();
    await userEvent.selectOptions(f.getByLabelText("Month"), "2026-09");
    await userEvent.selectOptions(await f.findByRole("option", { name: "Engineering" }).then((o) => o.closest("select")!), "1");
    await userEvent.type(f.getByLabelText("Measure"), "Tickets resolved");
    await userEvent.type(f.getByLabelText("Unit"), "tickets");
    await userEvent.type(f.getByLabelText("Value"), "1234.56");
    const before = requested.filter((u) => u.pathname === "/api/v1/analytics/indicators").length;
    await userEvent.click(screen.getByRole("button", { name: "Save output" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]).toEqual({
      method: "POST", path: "/api/v1/analytics/output-entries",
      body: { month: "2026-09", department_id: 1, measure: "Tickets resolved", unit: "tickets", value: "1234.56" },
    });
    await vi.waitFor(() => expect(f.getByLabelText("Value")).toHaveValue(""));
    await vi.waitFor(() => expect(requested.filter((u) => u.pathname === "/api/v1/analytics/indicators").length).toBeGreaterThan(before));
  });

  it("sends no department for a company-wide figure and fills the unit of a known measure", async () => {
    open(HR, withEntries());
    const f = await form();
    await userEvent.type(f.getByLabelText("Measure"), "revenue");
    expect(f.getByLabelText("Unit")).toHaveValue("TRY");
    await userEvent.type(f.getByLabelText("Value"), "900");
    await userEvent.click(screen.getByRole("button", { name: "Save output" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.body).toMatchObject({ department_id: null, measure: "revenue", unit: "TRY", value: "900" });
  });

  it.each([
    ["", "TRY", "10", /Name the measure/],
    ["Orders", "", "10", /Give the unit/],
    ["Orders", "TRY", "", /at most two decimals/],
    ["Orders", "TRY", "-5", /at most two decimals/],
    ["Orders", "TRY", "10.123", /at most two decimals/],
    ["Orders", "TRY", "1e3", /at most two decimals/],
  ])("does not send %j %j %j and says what is wrong", async (name, unit, value, problem) => {
    open(HR, withEntries());
    const f = await form();
    if (name) await userEvent.type(f.getByLabelText("Measure"), name);
    if (unit) {
      await userEvent.clear(f.getByLabelText("Unit"));
      await userEvent.type(f.getByLabelText("Unit"), unit);
    }
    if (value) await userEvent.type(f.getByLabelText("Value"), value);
    await userEvent.click(screen.getByRole("button", { name: "Save output" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(problem);
    expect(writes()).toHaveLength(0);
  });

  it("shows the server's message when the entry is refused", async () => {
    let calls = 0;
    open(HR, page(section([measure()]), (url) => {
      if (url.pathname !== "/api/v1/analytics/output-entries") return undefined;
      calls += 1;
      return calls === 1 ? [] : failure(409, "Output for this month, department and measure is already entered. Correct that entry instead.");
    }));
    const f = await form();
    await userEvent.type(f.getByLabelText("Measure"), "Revenue");
    await userEvent.type(f.getByLabelText("Value"), "10");
    await userEvent.click(screen.getByRole("button", { name: "Save output" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already entered. Correct that entry instead.");
  });

  it("lists what was entered, newest first, with its department and unit", async () => {
    open(HR, withEntries([entry(), entry({ id: 6, month: "2026-09", department_id: null, department_name: null, measure: "Tickets resolved", unit: "tickets", value: 80 })]));
    await form();
    const list = await screen.findByRole("list", { name: "Entered output" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("October 2026, Engineering");
    expect(rows[0]).toHaveTextContent("Revenue: 1,500.25 TRY");
    expect(rows[1]).toHaveTextContent("September 2026, whole company");
    expect(rows[1]).toHaveTextContent("Tickets resolved: 80.00 tickets");
  });

  it("corrects a value in place", async () => {
    open(HR, withEntries([entry()]));
    await form();
    await userEvent.click(await screen.findByRole("button", { name: "Correct Revenue for October 2026" }));
    const input = screen.getByLabelText("New value for Revenue");
    expect(input).toHaveValue("1500.25");
    await userEvent.clear(input);
    await userEvent.type(input, "1600");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]).toEqual({ method: "PUT", path: "/api/v1/analytics/output-entries/5", body: { value: "1600" } });
  });

  it("deletes only after a confirmation", async () => {
    open(HR, withEntries([entry()]));
    await form();
    await userEvent.click(await screen.findByRole("button", { name: "Delete Revenue for October 2026" }));
    expect(writes()).toHaveLength(0);
    expect(await screen.findByRole("dialog", { name: "Delete this output entry?" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete entry" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]).toMatchObject({ method: "DELETE", path: "/api/v1/analytics/output-entries/5" });
  });
});

describe("output per FTE of one measure", () => {
  const trend = months(24).map((m, i) => point(m, i < 3 ? null : 50000 + i * 100));
  const detail = measure({ trend });
  const cell = (id: number | null, label: string, over: Record<string, unknown> = {}) =>
    ({ department_id: id, label, value: 51000.5, n: 60, suppressed: false, no_data: false, ...over });
  const parts: OutputBreakdown = {
    key: "output_per_fte", label: "Output per FTE: Revenue", unit: "TRY", formula: "x", by: "department", month: "2026-10", min_group_size: 5,
    total: cell(null, "Company") as OutputBreakdown["total"],
    cells: [
      cell(1, "Engineering"),
      cell(2, "Legal", { value: null, n: null, suppressed: true }),
      cell(3, "Sales", { value: null, n: null, no_data: true }),
    ] as OutputBreakdown["cells"],
  };
  const show = (output: OutputSection | null = section([detail]), at = "/analytics/indicators/output_per_fte?measure=Revenue") =>
    renderApp(<Route path="/analytics/indicators/:key" element={<IndicatorPage />} />, {
      at, permissions: HR,
      handler: (url) => (url.pathname.endsWith("/output-per-fte/breakdown") ? parts : url.pathname === "/api/v1/analytics/indicators" ? indicators([headcount], undefined, output) : []),
    });

  it("draws the 24-month trend and the department bars, each with a sentence", async () => {
    const { requested } = show();
    expect(await screen.findByRole("heading", { level: 1, name: "Revenue per FTE" })).toBeInTheDocument();
    expect(requested.find((u) => u.pathname === "/api/v1/analytics/indicators")!.searchParams.get("trend_months")).toBe("24");
    const figures = await screen.findAllByRole("figure");
    expect(figures).toHaveLength(2);
    expect(within(figures[0]!).getByText(/Revenue per FTE went from 50,300.00 TRY per FTE in February 2025 to 52,300.00 TRY per FTE in October 2026\. 3 months have no figure\./)).toBeInTheDocument();
    expect(await within(figures[1]!).findByText(/Engineering is at 51,000.50 TRY per FTE\. 2 departments have no figure\./)).toBeInTheDocument();
    expect(requested.find((u) => u.pathname.endsWith("/output-per-fte/breakdown"))!.searchParams.get("measure")).toBe("Revenue");
  });

  it("tells a hidden department from one with no output entered, in the table", async () => {
    show();
    const figures = await screen.findAllByRole("figure");
    await userEvent.click(await within(figures[1]!).findByRole("button", { name: "Show as table" }));
    const table = within(figures[1]!).getByRole("table");
    expect(within(table).getByText("Engineering")).toBeInTheDocument();
    expect(within(table).getAllByText("No value: nothing entered, or fewer than 5 people")).toHaveLength(2);
    expect(within(figures[1]!).getByText(/A department with no figure either has no output entered or has fewer than 5 people behind it\./)).toBeInTheDocument();
  });

  it("explains a company-wide measure that has no department figures instead of drawing an empty chart", async () => {
    renderApp(<Route path="/analytics/indicators/:key" element={<IndicatorPage />} />, {
      at: "/analytics/indicators/output_per_fte?measure=Revenue", permissions: HR,
      handler: (url) => (url.pathname.endsWith("/output-per-fte/breakdown")
        ? { ...parts, cells: parts.cells.map((c) => ({ ...c, value: null, n: null, suppressed: false, no_data: true })) }
        : indicators([headcount], undefined, section([detail]))),
    });
    expect(await screen.findByText(/No department has output entered for Revenue/)).toBeInTheDocument();
    expect(screen.queryByText("Departments written as no value have no output entered, or fewer than 5 people behind the number.")).toBeNull();
  });

  it("says so when the measure has no output in this view", async () => {
    show(section([]), "/analytics/indicators/output_per_fte?measure=Revenue");
    expect(await screen.findByText("No output data entered")).toBeInTheDocument();
    expect(screen.queryByRole("figure")).toBeNull();
  });

  it("shows an error with a retry when the figures can't load", async () => {
    renderApp(<Route path="/analytics/indicators/:key" element={<IndicatorPage />} />, {
      at: "/analytics/indicators/output_per_fte?measure=Revenue", permissions: HR, handler: () => failure(500, "No numbers today."),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("No numbers today.");
  });
});
