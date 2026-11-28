import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ScenarioComparePage } from "@/features/analytics/ScenarioComparePage";
import { ScenarioEditorPage } from "@/features/analytics/ScenarioEditorPage";
import { ScenariosPage } from "@/features/analytics/ScenariosPage";
import { failure, Here, renderApp, type Handler } from "@/test/render";
import { department, months, scenario, scenarioListItem, scenarioResult } from "@/test/analyticsFixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HR = ["analytics:read:all", "analytics:cost:read", "analytics:plan"];
const READ_ONLY = ["analytics:read:all", "analytics:cost:read"];

const posted = () =>
  (globalThis.fetch as unknown as { mock: { calls: [unknown, RequestInit?][] } }).mock.calls
    .filter((c) => c[1]?.method && c[1].method !== "GET")
    .map((c) => ({ method: c[1]!.method!, path: new URL(String(c[0]), "http://localhost").pathname, body: c[1]!.body ? JSON.parse(String(c[1]!.body)) : undefined }));

describe("scenario list", () => {
  const items = [scenarioListItem(1, "Hire in Engineering"), scenarioListItem(2, "Pay raise", { headcount_delta: 0, cost_delta: -250_000, lever_kinds: ["compensation"] }), scenarioListItem(3, "Restructure", { lever_kinds: [] }), scenarioListItem(4, "Fourth"), scenarioListItem(5, "Fifth")];
  const open = (permissions: string[], body: unknown = items) =>
    renderApp(<><Route path="/analytics/scenarios" element={<><ScenariosPage /><Here /></>} /><Route path="/analytics/scenarios/compare" element={<Here />} /></>, {
      at: "/analytics/scenarios", permissions, handler: (url) => (url.pathname === "/api/v1/analytics/scenarios" ? body : null),
    });

  it("lists scenarios with owner, date and the year-end headcount and 12-month cost changes", async () => {
    open(HR);
    const row = (await screen.findByRole("link", { name: "Hire in Engineering" })).closest("tr")!;
    expect(row).toHaveTextContent("Selin Aydin");
    expect(row).toHaveTextContent("2026-11-24");
    expect(row).toHaveTextContent("+18");
    expect(row).toHaveTextContent("+TRY 4,120,000");
    const second = screen.getByRole("link", { name: "Pay raise" }).closest("tr")!;
    expect(second).toHaveTextContent("−TRY 250,000");
    expect(second).toHaveTextContent("Pay raise");
    expect(screen.getByRole("link", { name: "Restructure" }).closest("tr")).toHaveTextContent("No levers");
  });

  it("keeps Compare off until two are ticked, and stops at four", async () => {
    open(HR);
    const compare = await screen.findByRole("button", { name: "Compare selected" });
    expect(compare).toBeDisabled();
    expect(screen.getByText("Tick two to four scenarios to compare them.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Compare Hire in Engineering" }));
    expect(compare).toBeDisabled();
    expect(screen.getByText("1 selected. Tick at least one more.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Compare Pay raise" }));
    expect(compare).toBeEnabled();
    await userEvent.click(screen.getByRole("checkbox", { name: "Compare Restructure" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Compare Fourth" }));
    expect(screen.getByText("4 selected, the most you can compare.")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Compare Fifth" })).toBeDisabled();
    expect(compare).toBeEnabled();
  });

  it("opens the comparison with the ticked ids", async () => {
    open(HR);
    await userEvent.click(await screen.findByRole("checkbox", { name: "Compare Hire in Engineering" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Compare Fourth" }));
    await userEvent.click(screen.getByRole("button", { name: "Compare selected" }));
    expect(await screen.findByTestId("here")).toHaveTextContent("/analytics/scenarios/compare");
  });

  it("offers New scenario only with the planning permission", async () => {
    open(HR);
    expect(await screen.findByRole("link", { name: /New scenario/ })).toHaveAttribute("href", "/analytics/scenarios/new");
    cleanup();
    open(READ_ONLY);
    await screen.findByRole("link", { name: "Pay raise" });
    expect(screen.queryByRole("link", { name: /New scenario/ })).toBeNull();
  });

  it("shows empty, error and loading states", async () => {
    open(HR, []);
    expect(await screen.findByText("No saved scenarios yet")).toBeInTheDocument();
    cleanup();
    open(HR, failure(500, "Scenarios are unavailable."));
    expect(await screen.findByRole("alert")).toHaveTextContent("Scenarios are unavailable.");
    cleanup();
    open(HR);
    expect(await screen.findByRole("status")).toHaveTextContent("Loading scenarios");
  });

  it("shows the 403 page without both the read and the cost permission", async () => {
    const { requested } = open(["analytics:read:all"]);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.startsWith("/api/v1/analytics"))).toBe(false);
    cleanup();
    open(["analytics:cost:read"]);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
  });
});

describe("scenario editor", () => {
  const base: Handler = (url) => {
    if (url.pathname === "/api/v1/directory/departments") return [department(1, "Engineering"), department(2, "Legal")];
    return null;
  };
  const routes = (
    <>
      <Route path="/analytics/scenarios/new" element={<ScenarioEditorPage />} />
      <Route path="/analytics/scenarios/:id" element={<><ScenarioEditorPage /><Here /></>} />
    </>
  );
  const openNew = (permissions = HR, extra: Handler = () => null) =>
    renderApp(routes, { at: "/analytics/scenarios/new", permissions, handler: (u) => base(u) ?? extra(u) });

  async function addHire() {
    await userEvent.click(await screen.findByRole("button", { name: "Add hiring row" }));
    const row = screen.getByRole("group", { name: "Hiring row 1" });
    await userEvent.selectOptions(within(row).getByLabelText("Department"), "1");
    await userEvent.selectOptions(within(row).getByLabelText("Starts in"), "2");
    await userEvent.clear(within(row).getByLabelText("Hires"));
    await userEvent.type(within(row).getByLabelText("Hires"), "4");
    await userEvent.type(within(row).getByLabelText("Annual cost per hire"), "600000");
  }

  it("simulates the levers it was given and writes the cost and headcount sentence from the result", async () => {
    openNew(HR, (u) => (u.pathname.endsWith("/simulate") ? scenarioResult() : null));
    await addHire();
    await userEvent.click(screen.getByRole("button", { name: "Run simulation" }));
    expect(await screen.findByTestId("scenario-sentence")).toHaveTextContent("Cost +TRY 4,120,000 over 12 months; year-end headcount +18.");
    expect(posted().find((p) => p.path.endsWith("/simulate"))!.body).toEqual({
      levers: { hiring: [{ department_id: 1, month: 2, count: 4, annual_cost_per_hire: 600000 }], restructuring: [], compensation: [] },
    });
    expect(screen.getAllByRole("figure")).toHaveLength(2);
    expect(screen.getByText("A raise does not change turnover in this model.")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: /by department/i });
    expect(within(table).getByText("Hidden: fewer than 5 people")).toBeInTheDocument();
  });

  it("states a negative result with a minus sign, and one-off severance in words", async () => {
    const r = scenarioResult({ deltas: { ...scenarioResult().deltas, cost_12_months: -900_000, headcount_end: -6 } });
    r.scenario.totals.one_off_total = 300_000;
    openNew(HR, (u) => (u.pathname.endsWith("/simulate") ? r : null));
    await userEvent.click(await screen.findByRole("button", { name: "Run simulation" }));
    expect(await screen.findByTestId("scenario-sentence")).toHaveTextContent("Cost −TRY 900,000 over 12 months; year-end headcount −6. Of the cost, TRY 300,000 is one-off (severance).");
  });

  it("explains what is wrong, and sends nothing, when a row breaks a limit", async () => {
    openNew();
    await userEvent.click(await screen.findByRole("button", { name: "Add pay raise row" }));
    await userEvent.type(screen.getByLabelText("Raise (%)"), "45");
    await userEvent.click(screen.getByRole("button", { name: "Run simulation" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Pay raise row 1: raise must be a number from 0 to 30.");
    expect(posted()).toHaveLength(0);
  });

  it("asks which department or grade a scoped raise covers", async () => {
    openNew();
    await userEvent.click(await screen.findByRole("button", { name: "Add pay raise row" }));
    await userEvent.type(screen.getByLabelText("Raise (%)"), "5");
    await userEvent.selectOptions(screen.getByLabelText("Applies to"), "pay_grade");
    expect(screen.getByLabelText("Pay grade")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Run simulation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Pay raise row 1: say which pay grade it covers.");
  });

  it("rejects moving people into the same department", async () => {
    openNew();
    await userEvent.click(await screen.findByRole("button", { name: "Add restructuring row" }));
    const row = screen.getByRole("group", { name: "Restructuring row 1" });
    await userEvent.selectOptions(within(row).getByLabelText("From department"), "1");
    await userEvent.selectOptions(within(row).getByLabelText("Move people to"), "1");
    await userEvent.click(screen.getByRole("button", { name: "Run simulation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("the two departments must differ");
  });

  it("removes a row", async () => {
    openNew();
    await addHire();
    await userEvent.click(screen.getByRole("button", { name: "Remove hiring row 1" }));
    expect(screen.queryByRole("group", { name: "Hiring row 1" })).toBeNull();
  });

  it("shows the server's reason when a simulation fails", async () => {
    openNew(HR, (u) => (u.pathname.endsWith("/simulate") ? failure(422, "Legal has fewer than 5 people.") : null));
    await userEvent.click(await screen.findByRole("button", { name: "Run simulation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Legal has fewer than 5 people.");
  });

  it("saves under a name, then goes to the saved scenario", async () => {
    openNew(HR, (u) => (u.pathname === "/api/v1/analytics/scenarios" ? scenario(9, "Engineering growth") : u.pathname === "/api/v1/analytics/scenarios/9" ? scenario(9, "Engineering growth") : null));
    await addHire();
    await userEvent.click(screen.getByRole("button", { name: "Save scenario" }));
    expect(await screen.findByText("Give the scenario a name.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Scenario name"), "Engineering growth");
    await userEvent.click(screen.getByRole("button", { name: "Save scenario" }));
    expect(await screen.findByTestId("here")).toHaveTextContent("/analytics/scenarios/9");
    const save = posted().find((p) => p.path === "/api/v1/analytics/scenarios")!;
    expect(save.method).toBe("POST");
    expect(save.body.name).toBe("Engineering growth");
    expect(save.body.levers.hiring).toHaveLength(1);
  });

  it("offers no save without the planning permission", async () => {
    openNew(READ_ONLY);
    await screen.findByRole("button", { name: "Run simulation" });
    expect(screen.queryByRole("button", { name: "Save scenario" })).toBeNull();
    expect(screen.getByText("Saving a scenario needs the planning permission.")).toBeInTheDocument();
  });

  describe("a saved scenario", () => {
    const openSaved = (s = scenario(5, "Autumn hiring")) =>
      renderApp(routes, { at: "/analytics/scenarios/5", permissions: HR, handler: (u) => base(u) ?? (u.pathname === "/api/v1/analytics/scenarios/5" ? s : null) });

    it("loads its levers and its saved result", async () => {
      openSaved();
      expect(await screen.findByRole("heading", { level: 1, name: "Autumn hiring" })).toBeInTheDocument();
      expect(screen.getByTestId("scenario-sentence")).toHaveTextContent("Cost +TRY 4,120,000 over 12 months; year-end headcount +18.");
      const row = screen.getByRole("group", { name: "Hiring row 1" });
      expect(within(row).getByLabelText("Hires")).toHaveValue(4);
      expect(within(row).getByLabelText("Starts in")).toHaveValue("2");
    });

    it("updates with PUT, and deletes after a confirmation", async () => {
      openSaved();
      await userEvent.click(await screen.findByRole("button", { name: "Save changes" }));
      await vi.waitFor(() => expect(posted().some((p) => p.method === "PUT" && p.path === "/api/v1/analytics/scenarios/5")).toBe(true));
      await userEvent.click(screen.getByRole("button", { name: "Delete" }));
      expect(await screen.findByText(/will be removed from the list/)).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Delete scenario" }));
      await vi.waitFor(() => expect(posted().some((p) => p.method === "DELETE" && p.path === "/api/v1/analytics/scenarios/5")).toBe(true));
    });

    it("tells a non-owner it is read-only and hides save and delete", async () => {
      openSaved(scenario(5, "Autumn hiring", { can_edit: false }));
      expect(await screen.findByText(/Only the owner or an HR admin can change this scenario/)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
      expect(screen.getByRole("button", { name: "Run simulation" })).toBeEnabled();
    });

    it("shows an error when it can't be loaded", async () => {
      renderApp(routes, { at: "/analytics/scenarios/5", permissions: HR, handler: (u) => (u.pathname === "/api/v1/analytics/scenarios/5" ? failure(404, "Scenario not found.") : null) });
      expect(await screen.findByRole("alert")).toHaveTextContent("Scenario not found.");
    });
  });

  it("shows the 403 page without cost access", async () => {
    openNew(["analytics:read:all", "analytics:plan"]);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
  });
});

describe("scenario comparison", () => {
  const col = (id: number, name: string, delta: number, as_of = "2026-11-24") => ({
    id, name, as_of, headcount_end: 250 + id, headcount_delta: id * 3, cost_12_months: 60_000_000 + delta, cost_delta: delta, capacity_12_months: 360000, capacity_delta: 1200,
    series: months(12, 2027, 10).map((month, i) => ({ month, headcount: 250, fte: 250, cost: 5_000_000 + id * 1000 * i, capacity_hours: 30000, one_off_cost: 0 })),
  });
  const open = (at: string, body: unknown, permissions = HR) =>
    renderApp(<Route path="/analytics/scenarios/compare" element={<ScenarioComparePage />} />, { at, permissions, handler: (u) => (u.pathname === "/api/v1/analytics/scenarios/compare" ? body : null) });

  it("puts each scenario in a column, with the same measures in the rows", async () => {
    const { requested } = open("/analytics/scenarios/compare?ids=1,2", { same_as_of: true, columns: [col(1, "Hire", 4_120_000), col(2, "Raise", -250_000)] });
    const table = await screen.findByRole("table", { name: "Scenarios side by side" });
    expect(requested.find((u) => u.pathname.endsWith("/compare"))!.searchParams.get("ids")).toBe("1,2");
    expect(within(table).getByRole("link", { name: "Hire" })).toHaveAttribute("href", "/analytics/scenarios/1");
    expect(within(table).getByRole("link", { name: "Raise" })).toHaveAttribute("href", "/analytics/scenarios/2");
    const costRow = within(table).getByText("Cost change").closest("tr")!;
    expect(costRow).toHaveTextContent("+TRY 4,120,000");
    expect(costRow).toHaveTextContent("−TRY 250,000");
    expect(screen.getByText("All of these ran on the same data, as of 2026-11-24.")).toBeInTheDocument();
  });

  it("draws the changes as bars and the months as one line per scenario, each with a sentence", async () => {
    open("/analytics/scenarios/compare?ids=1,2", { same_as_of: true, columns: [col(1, "Hire", 4_120_000), col(2, "Raise", -250_000)] });
    const figures = await screen.findAllByRole("figure");
    expect(figures).toHaveLength(3);
    expect(within(figures[0]!).getByText("Cost change over 12 months: Hire +TRY 4,120,000; Raise −TRY 250,000.")).toBeInTheDocument();
    expect(within(figures[2]!).getByText("Monthly cost for the next 12 months in 2 scenarios.")).toBeInTheDocument();
  });

  it("warns when the scenarios ran on different dates", async () => {
    open("/analytics/scenarios/compare?ids=1,2", { same_as_of: false, columns: [col(1, "Hire", 1), col(2, "Raise", 2, "2026-11-10")] });
    expect(await screen.findByText("These ran on different dates")).toBeInTheDocument();
  });

  it.each(["", "?ids=1", "?ids=1,2,3,4,5", "?ids=1,1", "?ids=a,b"])("asks for two to four scenarios, and makes no request, for %j", async (qs) => {
    const { requested } = open(`/analytics/scenarios/compare${qs}`, {});
    expect(await screen.findByText("Choose two to four scenarios")).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.endsWith("/compare"))).toBe(false);
  });

  it("shows the server's message when a scenario is missing", async () => {
    open("/analytics/scenarios/compare?ids=1,99", failure(404, "Scenario 99 not found."));
    expect(await screen.findByRole("alert")).toHaveTextContent("Scenario 99 not found.");
  });

  it("shows the 403 page without cost access", async () => {
    open("/analytics/scenarios/compare?ids=1,2", {}, ["analytics:read:all"]);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
  });
});
