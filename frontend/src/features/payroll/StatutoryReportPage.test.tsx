import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { renderApp } from "@/test/render";
import { StatutoryReportPage } from "./StatutoryReportPage";
import { NOTICE } from "./testData";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const row = (id: number | null, name: string, headcount: number, gross: string) => ({
  department_id: id, department_name: name, headcount, gross, ssi_base: gross,
  employee_ssi: "100.00", employer_ssi: "150.00", employee_unemployment: "10.00", employer_unemployment: "20.00",
  income_tax: "300.00", stamp_tax: "40.00", net: "5000.00",
});

const report = {
  run_id: 7, period: "2026-11", data_notice: NOTICE,
  rows: [row(1, "Engineering", 3, "30000.00"), row(2, "People", 2, "20000.00"), row(null, "Total", 5, "50000.00")],
};

function open(handler: (url: URL) => unknown) {
  return renderApp(<Route path="/payroll/runs/:id/report" element={<StatutoryReportPage />} />, {
    at: "/payroll/runs/7/report",
    permissions: ["payroll:read", "payroll:report"],
    handler,
  });
}

describe("statutory report", () => {
  it("sets the Total row apart in the table footer, after the departments", async () => {
    open((url) => (url.pathname.endsWith("/statutory-report") ? report : null));
    const total = (await screen.findByRole("rowheader", { name: "Total" })).closest("tr")!;
    expect(total.closest("tfoot")).not.toBeNull();
    expect(within(total).getAllByText(/50,000\.00/).length).toBeGreaterThan(0); // gross, and the SSI base in the fixture
    expect(screen.getByRole("rowheader", { name: "Engineering" }).closest("tbody")).not.toBeNull();
    expect(screen.getAllByRole("row")).toHaveLength(1 + 2 + 1); // header, two departments, total
    expect(screen.getByText(NOTICE)).toBeInTheDocument();
  });

  it("explains that the report waits for approval instead of showing an error", async () => {
    open(() => new Response(JSON.stringify({ error: { code: "run_not_approved", message: "Run is not approved." } }), { status: 409, headers: { "Content-Type": "application/json" } }));
    expect(await screen.findByText("The report is available once the run is approved")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("downloads the CSV through a temporary link", async () => {
    const created: string[] = [];
    const original = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
    URL.createObjectURL = (b: Blob | MediaSource) => { created.push((b as Blob).type); return "blob:test"; };
    URL.revokeObjectURL = () => {};
    try {
      const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
      const { requested } = open((url) =>
        url.searchParams.get("format") === "csv" ? new Response("a,b\n1,2\n", { headers: { "Content-Type": "text/csv" } }) : report);
      await userEvent.click(await screen.findByRole("button", { name: /Download CSV/ }));
      await vi.waitFor(() => expect(click).toHaveBeenCalledTimes(1));
      expect(requested.some((u) => u.searchParams.get("format") === "csv")).toBe(true);
      expect(created).toEqual(["text/csv"]);
    } finally {
      URL.createObjectURL = original.create;
      URL.revokeObjectURL = original.revoke;
    }
  });
});
