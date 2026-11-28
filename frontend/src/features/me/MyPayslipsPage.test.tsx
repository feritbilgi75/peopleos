import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { payslip } from "@/features/payroll/testData";
import { failure, renderApp } from "@/test/render";
import { MyPayslipsPage } from "./MyPayslipsPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(list: unknown) {
  return renderApp(<Route path="/" element={<MyPayslipsPage />} />, {
    permissions: ["directory:read", "ess:use"],
    handler: (url) => {
      if (url.pathname === "/api/v1/hr/payroll/payslips/me") return list;
      if (url.pathname === "/api/v1/hr/payroll/payslips/11") return payslip(11, "2026-10");
      return null;
    },
  });
}

describe("my payslips", () => {
  it("says there are none yet, and still carries the demo-data notice", async () => {
    open([]);
    expect(await screen.findByText("No approved payslips yet")).toBeInTheDocument();
    expect(screen.getByText(/Fictional demo data/)).toBeInTheDocument();
  });

  it("lists payslips by month and opens one with its lines", async () => {
    open([{ id: 11, run_id: 3, period: "2026-10", gross: "57000.00", net: "44210.55" }]);
    const row = (await screen.findByRole("button", { name: "October 2026" })).closest("tr")!;
    expect(within(row).getByText(/44,210\.55/)).toBeInTheDocument();
    await userEvent.click(within(row).getByRole("button", { name: "October 2026" }));
    const dialog = await screen.findByRole("dialog", { name: /Payslip, October 2026/ });
    expect(await within(dialog).findByText("Base salary")).toBeInTheDocument();
    expect(within(dialog).getByText("**** 1234")).toBeInTheDocument();
  });

  it("shows only what the server sent: one row per payslip, nobody else's name", async () => {
    open([{ id: 11, run_id: 3, period: "2026-10", gross: "1.00", net: "1.00" }]);
    await screen.findByRole("button", { name: "October 2026" });
    expect(screen.getAllByRole("row")).toHaveLength(2); // header + one payslip
    expect(screen.queryByText(/Employee number|Department/)).toBeNull();
  });

  it("explains a failed load", async () => {
    open(failure(500, "Payslips are unavailable."));
    expect(await screen.findByText("Payslips are unavailable.")).toBeInTheDocument();
  });
});
