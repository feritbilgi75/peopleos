import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ForecastPage } from "@/features/analytics/ForecastPage";
import { failure, renderApp, type Handler } from "@/test/render";
import { department, forecast, savedForecast } from "@/test/analyticsFixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PLANNER = ["analytics:read:all", "analytics:cost:read", "analytics:plan"];

interface Calls { previews: unknown[]; saves: unknown[] }
function open(permissions: string[], over: { preview?: unknown; saved?: unknown[]; save?: unknown } = {}) {
  const calls: Calls = { previews: [], saves: [] };
  // The handler sees URLs only, so the method comes from the last call the fetch stub recorded.
  const posting = () => (globalThis.fetch as unknown as { mock: { calls: [unknown, RequestInit?][] } }).mock.calls.at(-1)?.[1]?.method === "POST";
  const handler: Handler = (url) => {
    if (url.pathname === "/api/v1/analytics/forecasts/preview") return over.preview ?? forecast();
    if (url.pathname === "/api/v1/analytics/forecasts/7") return savedForecast(7, "Autumn plan", { planning: { ...forecast().planning, growth_pct: 5 } });
    if (url.pathname === "/api/v1/analytics/forecasts") return over.save !== undefined && posting() ? over.save : over.saved ?? [];
    if (url.pathname === "/api/v1/directory/departments") return [department(1, "Engineering")];
    return null;
  };
  const r = renderApp(<Route path="/analytics/forecast" element={<ForecastPage />} />, { at: "/analytics/forecast", permissions, handler });
  // Bodies of the POSTs, read from the stubbed fetch.
  const fetchMock = globalThis.fetch as unknown as { mock: { calls: [unknown, RequestInit?][] } };
  return { ...r, bodies: () => fetchMock.mock.calls.filter((c) => c[1]?.method === "POST").map((c) => ({ url: new URL(String(c[0]), "http://localhost").pathname, body: JSON.parse(String(c[1]!.body)) })), calls };
}

describe("forecast page", () => {
  it("shows a first forecast straight away, from the API, with a text summary and a range note", async () => {
    const { bodies } = open(PLANNER);
    const fig = await screen.findByRole("figure", { name: /history and forecast/ });
    expect(within(fig).getByText(/It is forecast at 236\.0 in October 2027, with an approximate 95% range of/)).toBeInTheDocument();
    expect(within(fig).getByText("Approximate 95% range. It is not a guarantee.")).toBeInTheDocument();
    expect(within(fig).getByRole("button", { name: "Show as table" })).toBeInTheDocument();
    expect(bodies()[0]).toMatchObject({ url: "/api/v1/analytics/forecasts/preview", body: { target: "headcount", horizon: 12, method: "auto", growth_pct: 0 } });
  });

  it("states both holdout errors and explains the two methods in plain words", async () => {
    open(PLANNER);
    const line = await screen.findByTestId("mape-line");
    expect(line).toHaveTextContent("Holt linear trend, holdout MAPE 2.4%. Moving average, holdout MAPE 3.9%.");
    expect(screen.getByText(/The mean of the last three months, repeated for every month ahead/)).toBeInTheDocument();
    expect(screen.getByText(/one with the lower holdout error/)).toBeInTheDocument();
  });

  it("lists required headcount, staffing gap, capacity hours and personnel cost from the response", async () => {
    open(PLANNER);
    await screen.findByText("Required headcount");
    expect(screen.getByText("254.9")).toBeInTheDocument();
    expect(screen.getByText("18.9 (hires needed)")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Capacity and personnel cost for each forecast month" });
    expect(within(table).getByRole("columnheader", { name: "Personnel cost" })).toBeInTheDocument();
    expect(within(table).getAllByText("36,000")).toHaveLength(12);
    expect(within(table).getAllByText("TRY 5,200,000")).toHaveLength(12);
  });

  it("leaves out the cost column and the raise inputs without cost access", async () => {
    open(["analytics:read:all", "analytics:plan"], { preview: forecast({ planning: { ...forecast().planning, personnel_cost: null } }) });
    const table = await screen.findByRole("table", { name: /Capacity/ });
    expect(within(table).queryByRole("columnheader", { name: "Personnel cost" })).toBeNull();
    expect(screen.queryByLabelText("Pay raise (%)")).toBeNull();
    expect(screen.queryByRole("option", { name: "Labour cost per month" })).toBeNull();
  });

  it("sends the chosen inputs when the user previews again", async () => {
    const { bodies } = open(PLANNER);
    await screen.findByTestId("mape-line");
    await userEvent.selectOptions(screen.getByLabelText("Method"), "holt");
    await userEvent.clear(screen.getByLabelText("Months ahead"));
    await userEvent.type(screen.getByLabelText("Months ahead"), "6");
    await userEvent.clear(screen.getByLabelText("Growth goal (%)"));
    await userEvent.type(screen.getByLabelText("Growth goal (%)"), "8");
    await userEvent.selectOptions(screen.getByLabelText("Department"), "1");
    await userEvent.click(screen.getByRole("button", { name: "Preview forecast" }));
    await vi.waitFor(() => expect(bodies().filter((b) => b.url.endsWith("/preview"))).toHaveLength(2));
    expect(bodies()[1]!.body).toMatchObject({ method: "holt", horizon: 6, growth_pct: 8, department_id: 1 });
  });

  it("catches an out-of-range horizon before asking the server", async () => {
    const { bodies } = open(PLANNER);
    await screen.findByTestId("mape-line");
    await userEvent.clear(screen.getByLabelText("Months ahead"));
    await userEvent.type(screen.getByLabelText("Months ahead"), "30");
    await userEvent.click(screen.getByRole("button", { name: "Preview forecast" }));
    expect(await screen.findByText("Use a whole number from 1 to 24.")).toBeInTheDocument();
    expect(bodies()).toHaveLength(1);
  });

  it("saves the forecast on screen under a name, and refuses a blank name", async () => {
    const { bodies } = open(PLANNER);
    await screen.findByTestId("mape-line");
    await userEvent.click(screen.getByRole("button", { name: "Save forecast" }));
    expect(await screen.findByText("Give the forecast a name.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Name"), "Q1 plan");
    await userEvent.click(screen.getByRole("button", { name: "Save forecast" }));
    await vi.waitFor(() => expect(bodies().some((b) => b.url === "/api/v1/analytics/forecasts")).toBe(true));
    expect(bodies().find((b) => b.url === "/api/v1/analytics/forecasts")!.body).toMatchObject({ name: "Q1 plan", target: "headcount", horizon: 12 });
  });

  it("says so when the same forecast was already saved, and names the run that exists", async () => {
    const { bodies } = open(PLANNER, { save: savedForecast(9, "Q1 plan", { already_saved: true }) });
    await screen.findByTestId("mape-line");
    await userEvent.type(screen.getByLabelText("Name"), "Another title");
    await userEvent.click(screen.getByRole("button", { name: "Save forecast" }));
    await vi.waitFor(() => expect(bodies().some((b) => b.url === "/api/v1/analytics/forecasts")).toBe(true));
    expect(await screen.findByText('This forecast is already saved as "Q1 plan". No new run was added.')).toBeInTheDocument();
  });

  it("offers no save form without the planning permission", async () => {
    open(["analytics:read:all"]);
    await screen.findByTestId("mape-line");
    expect(screen.queryByRole("button", { name: "Save forecast" })).toBeNull();
    expect(screen.getByText("Saving a forecast needs the planning permission.")).toBeInTheDocument();
  });

  it("lists saved forecasts and opens one from the API", async () => {
    const item = { id: 7, name: "Autumn plan", target: "headcount", department_id: null, method: "holt", horizon: 12, created_at: "2026-11-20T09:00:00Z", created_by_user_id: 1, mape: forecast().mape };
    open(PLANNER, { saved: [item] });
    expect(await screen.findByText("Autumn plan")).toBeInTheDocument();
    expect(screen.getByText(/Whole company, 12 months, Holt linear trend, MAPE 2.4%/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Open Autumn plan" }));
    expect(await screen.findByText("Saved forecast: Autumn plan")).toBeInTheDocument();
    expect(screen.getByText("This is already a saved forecast.")).toBeInTheDocument();
  });

  it("says nothing is saved when the list is empty", async () => {
    open(PLANNER);
    expect(await screen.findByText(/Nothing saved yet/)).toBeInTheDocument();
  });

  it("shows the server's reason when the forecast can't be made", async () => {
    open(PLANNER, { preview: failure(422, "Not enough history: 12 months are needed.") });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Not enough history: 12 months are needed.");
    expect(within(alert).getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("notes months that were filled in, and that the data is synthetic", async () => {
    const f = forecast();
    open(PLANNER, { preview: { ...f, history: f.history.map((h, i) => (i === 2 ? { ...h, filled: true } : h)) } });
    expect(await screen.findByText(/One month was filled in because no value was recorded: Jan 25\./)).toBeInTheDocument();
    expect(screen.getByText("Built from synthetic demo data. The numbers say nothing about a real company.")).toBeInTheDocument();
  });

  it("shows the 403 page, and makes no request, without permission", async () => {
    const { requested } = open(["analytics:read:team"]);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.startsWith("/api/v1/analytics"))).toBe(false);
  });
});
