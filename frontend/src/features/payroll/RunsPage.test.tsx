import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { failure, Here, renderApp } from "@/test/render";
import { RunsPage } from "./RunsPage";
import { formatPeriod, nextPeriod } from "./shared";
import { run } from "./testData";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(runs: unknown, permissions = ["payroll:read", "payroll:manage"]) {
  return renderApp(
    <>
      <Route path="/" element={<RunsPage />} />
      <Route path="/payroll/runs/:id" element={<Here />} />
    </>,
    { permissions, handler: (url) => (url.pathname === "/api/v1/hr/payroll/runs" ? runs : null) },
  );
}

describe("payroll runs list", () => {
  it("names every status in words, never by colour alone", async () => {
    open([run(3, "2026-12", "draft"), run(2, "2026-11", "calculated"), run(1, "2026-10", "approved")]);
    expect(await screen.findByText("Draft")).toBeInTheDocument();
    expect(screen.getByText("Calculated, awaiting approval")).toBeInTheDocument();
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "November 2026" })).toHaveAttribute("href", "/payroll/runs/2");
    expect(screen.getAllByText(/Fictional demo data/).length).toBeGreaterThan(0);
  });

  it("shows amounts as formatted money and opens a run from the keyboard-reachable link", async () => {
    open([run(5, "2026-11", "approved")]);
    const row = (await screen.findByRole("link", { name: "November 2026" })).closest("tr")!;
    expect(within(row).getByText(/684,000\.00/)).toBeInTheDocument();
    await userEvent.click(within(row).getByRole("link"));
    expect(await screen.findByTestId("here")).toHaveTextContent("/payroll/runs/5");
  });

  it("says so when there is nothing yet, and offers the first period to people who can manage", async () => {
    open([]);
    expect(await screen.findByText(/No payroll periods yet\. Use New period/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /New period/ })).toBeInTheDocument();
  });

  it("hides New period for people without payroll:manage", async () => {
    open([run(1, "2026-10", "approved")], ["payroll:read"]);
    await screen.findByText("Approved");
    expect(screen.queryByRole("button", { name: /New period/ })).toBeNull();
    expect(screen.queryByRole("link", { name: "Bank change requests" })).toBeNull();
  });

  it("proposes the month after the latest run and rejects a malformed period before calling the server", async () => {
    const { requested } = open([run(1, "2026-12", "approved")]);
    await userEvent.click(await screen.findByRole("button", { name: /New period/ }));
    const field = await screen.findByLabelText("Period");
    expect(field).toHaveValue("2027-01");
    await userEvent.clear(field);
    await userEvent.type(field, "2027-13");
    await userEvent.click(screen.getByRole("button", { name: "Create period" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use the YYYY-MM format");
    expect(requested.filter((u) => u.pathname.endsWith("/payroll/runs"))).toHaveLength(1); // only the list GET
  });

  it("explains a failed load and offers a retry", async () => {
    open(failure(500, "The ledger is down."));
    expect(await screen.findByText("The ledger is down.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

describe("period helpers", () => {
  it("formats and advances YYYY-MM", () => {
    expect(formatPeriod("2026-11")).toBe("November 2026");
    expect(formatPeriod("nonsense")).toBe("nonsense");
    expect(nextPeriod("2026-12")).toBe("2027-01");
    expect(nextPeriod("2026-02")).toBe("2026-03");
  });
});
