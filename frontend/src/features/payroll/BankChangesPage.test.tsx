import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { renderApp } from "@/test/render";
import { BankChangesPage } from "./BankChangesPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// renderApp answers /me with employee_id 5. The API only ever sends the masked IBAN.
const change = (id: number, employee_id: number, name: string, status = "pending") => ({
  id, employee_id, employee_name: name, employee_number: `E-${employee_id}`, iban_masked: "TR** **** **** **** **** **12 34",
  holder_name: name, status, requested_at: "2026-11-20T09:00:00Z", decided_at: status === "pending" ? null : "2026-11-21T09:00:00Z", note: null,
});

function open(rows: unknown) {
  return renderApp(<Route path="/" element={<BankChangesPage />} />, {
    permissions: ["payroll:read", "payroll:manage"],
    handler: (url) => {
      if (url.pathname.endsWith("/decide")) return change(1, 8, "Someone Else", "approved");
      return url.pathname === "/api/v1/hr/bank-changes" ? rows : null;
    },
  });
}

describe("bank change queue", () => {
  it("shows the masked IBAN and never a full one", async () => {
    open([change(1, 8, "Someone Else")]);
    expect(await screen.findByText("TR** **** **** **** **** **12 34")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/TR\d{2}\s?\d{4}/);
    expect(screen.getByText("Waiting for a decision")).toBeInTheDocument();
  });

  it("asks the server for the chosen status", async () => {
    const { requested } = open([]);
    expect(await screen.findByText("Nothing is waiting for a decision.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Approved" }));
    expect(await screen.findByText("No approved bank changes.")).toBeInTheDocument();
    expect(requested.map((u) => u.searchParams.get("status")).filter(Boolean)).toEqual(["pending", "approved"]);
  });

  it("blocks deciding your own change and says someone else has to", async () => {
    open([change(2, 5, "Test User")]);
    await userEvent.click(await screen.findByRole("button", { name: "Review bank change for Test User" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("This is your own bank change");
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
  });

  it("sends the decision with the note", async () => {
    open([change(1, 8, "Someone Else")]);
    await userEvent.click(await screen.findByRole("button", { name: "Review bank change for Someone Else" }));
    await userEvent.type(await screen.findByLabelText("Note"), "Checked with the employee");
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await vi.waitFor(() => {
      const call = vi.mocked(fetch).mock.calls.find(([u]) => String(u).endsWith("/bank-changes/1/decide"));
      expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({ decision: "approve", note: "Checked with the employee" });
    });
  });
});
