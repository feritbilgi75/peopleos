import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/services/api";
import { analyticsApi } from "./analytics";

function stubFetch(answer: () => Response) {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(answer()));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
const ok = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const call = (m: ReturnType<typeof stubFetch>, i = 0) => {
  const [url, init] = m.mock.calls[i]!;
  return { url: new URL(String(url), "http://localhost"), init };
};

beforeEach(() => {
  document.cookie = "peopleos_csrf=token-9";
});
afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "peopleos_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("analyticsApi reads", () => {
  it("asks for indicators with the department and month, and drops empty filters", async () => {
    const m = stubFetch(() => ok({ indicators: [] }));
    await analyticsApi.indicators({ department_id: 4, month: "2026-10", trend_months: 24 });
    const { url, init } = call(m);
    expect(url.pathname).toBe("/api/v1/analytics/indicators");
    expect(Object.fromEntries(url.searchParams)).toEqual({ department_id: "4", month: "2026-10", trend_months: "24" });
    expect(init?.method).toBe("GET");
    await analyticsApi.indicators({});
    expect(call(m, 1).url.search).toBe("");
  });

  it("asks for the department breakdown of one indicator", async () => {
    const m = stubFetch(() => ok({ cells: [] }));
    await analyticsApi.breakdown("turnover_rate", { month: "2026-10" });
    const { url } = call(m);
    expect(url.pathname).toBe("/api/v1/analytics/indicators/turnover_rate/breakdown");
    expect(url.searchParams.get("by")).toBe("department");
    expect(url.searchParams.get("month")).toBe("2026-10");
  });

  it("joins scenario ids with commas for a comparison", async () => {
    const m = stubFetch(() => ok({ columns: [] }));
    await analyticsApi.compareScenarios([3, 5, 8]);
    expect(call(m).url.searchParams.get("ids")).toBe("3,5,8");
  });

  it("lists attrition scores with filter and paging", async () => {
    const m = stubFetch(() => ok({ items: [] }));
    await analyticsApi.riskScores({ department_id: 2, band: "high", limit: 25, offset: 50 });
    expect(Object.fromEntries(call(m).url.searchParams)).toEqual({ department_id: "2", band: "high", limit: "25", offset: "50" });
  });

  it("asks for the department summary and the skill views on their own paths", async () => {
    const m = stubFetch(() => ok({}));
    await analyticsApi.riskSummary();
    await analyticsApi.skillGaps({ department_id: 7 });
    await analyticsApi.roleCoverage();
    await analyticsApi.employeeMatches(12);
    expect(m.mock.calls.map((c) => new URL(String(c[0]), "http://localhost").pathname)).toEqual([
      "/api/v1/analytics/attrition/summary",
      "/api/v1/analytics/skills/gaps",
      "/api/v1/analytics/skills/role-coverage",
      "/api/v1/analytics/skills/employees/12/matches",
    ]);
  });
});

describe("analyticsApi writes", () => {
  it("sends the CSRF header and a JSON body when it saves a forecast", async () => {
    const m = stubFetch(() => ok({ id: 1 }, 201));
    const body = { name: "Plan", target: "headcount" as const, horizon: 12, method: "auto" as const, growth_pct: 8, raise_pct: 0, raise_month: 1 };
    await analyticsApi.saveForecast(body);
    const { url, init } = call(m);
    expect(url.pathname).toBe("/api/v1/analytics/forecasts");
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string>)["X-PeopleOS-CSRF"]).toBe("token-9");
    expect(JSON.parse(String(init?.body))).toEqual(body);
  });

  it("wraps the levers for a simulation", async () => {
    const m = stubFetch(() => ok({}));
    await analyticsApi.simulate({ hiring: [{ department_id: 1, month: 1, count: 2, annual_cost_per_hire: 600000 }] });
    expect(JSON.parse(String(call(m).init?.body))).toEqual({
      levers: { hiring: [{ department_id: 1, month: 1, count: 2, annual_cost_per_hire: 600000 }] },
    });
  });

  it("sends a review with decision and note to the employee's score", async () => {
    const m = stubFetch(() => ok({ id: 1 }, 201));
    await analyticsApi.addRiskReview(9, { decision: "disagree", note: "Moved teams last month." });
    const { url, init } = call(m);
    expect(url.pathname).toBe("/api/v1/analytics/attrition/scores/9/reviews");
    expect(JSON.parse(String(init?.body))).toEqual({ decision: "disagree", note: "Moved teams last month." });
  });

  it("trains with no body, activates by id and deletes a scenario", async () => {
    const m = stubFetch(() => ok({}));
    await analyticsApi.trainModel();
    await analyticsApi.activateModel(4);
    m.mockImplementation(() => Promise.resolve(new Response(null, { status: 204 })));
    await analyticsApi.deleteScenario(6);
    expect(call(m, 0).init?.body).toBeUndefined();
    expect(call(m, 1).url.pathname).toBe("/api/v1/analytics/attrition/models/4/activate");
    expect(call(m, 2).init?.method).toBe("DELETE");
    expect(call(m, 2).url.pathname).toBe("/api/v1/analytics/scenarios/6");
  });

  it("turns an error body into an ApiError with the server's words", async () => {
    stubFetch(() => new Response(JSON.stringify({ error: { code: "auc_below_floor", message: "Test AUC is below 0.60." } }), { status: 409 }));
    await expect(analyticsApi.activateModel(1)).rejects.toMatchObject({ status: 409, code: "auc_below_floor", message: "Test AUC is below 0.60." });
    await expect(analyticsApi.activateModel(1)).rejects.toBeInstanceOf(ApiError);
  });
});
