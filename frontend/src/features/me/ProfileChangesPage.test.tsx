import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ProfileChangesPage } from "./ProfileChangesPage";
import { apiError, jsonBody, renderMe, type Call } from "./testHarness";
import type { EssProfileChangeQueueItem } from "@/services/hr/ess";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const item = (over: Partial<EssProfileChangeQueueItem> = {}): EssProfileChangeQueueItem => ({
  change: { id: 3, first_name: null, last_name: "Yilmaz", work_email: "ayla.yilmaz@corvane.example", status: "pending", requested_at: "2026-11-24T09:00:00Z", decided_at: null, note: null },
  employee_id: 21,
  employee_number: "CV-10011",
  current_first_name: "Ayla",
  current_last_name: "Demir",
  current_work_email: "ayla.demir@corvane.example",
  ...over,
});

function open(opts: { rows?: EssProfileChangeQueueItem[]; decide?: (c: Call) => unknown } = {}) {
  return renderMe(<Route path="/" element={<ProfileChangesPage />} />, {
    permissions: ["employee:write", "ess:use"],
    handler: (c) => {
      const p = c.url.pathname;
      if (p === "/api/v1/hr/profile-changes") return opts.rows ?? [item()];
      if (p === "/api/v1/hr/profile-changes/3/decide") return opts.decide?.(c) ?? item({ change: { ...item().change, status: "approved" } });
      return null;
    },
  });
}

describe("ProfileChangesPage", () => {
  it("asks for the waiting queue and shows old and new values in the review dialog", async () => {
    const { calls } = open();
    await userEvent.click(await screen.findByRole("button", { name: "Review name or email change for Ayla Demir" }));
    expect(calls.find((c) => c.url.pathname === "/api/v1/hr/profile-changes")!.url.searchParams.get("status")).toBe("pending");
    const dialog = await screen.findByRole("dialog", { name: "Name or email change" });
    expect(within(dialog).getByText("Demir")).toBeInTheDocument();
    expect(within(dialog).getByText("Yilmaz")).toBeInTheDocument();
    expect(within(dialog).getByText("ayla.yilmaz@corvane.example")).toBeInTheDocument();
    expect(within(dialog).getByText(/sign-in account keeps its current email/)).toBeInTheDocument();
  });

  it("sends the decision with the note", async () => {
    const { writes } = open();
    await userEvent.click(await screen.findByRole("button", { name: /Review name or email change/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Note"), "Certificate seen");
    await userEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.url.pathname).toBe("/api/v1/hr/profile-changes/3/decide");
    expect(jsonBody(writes()[0]!)).toEqual({ decision: "approve", note: "Certificate seen" });
    expect(await screen.findByText("Change approved")).toBeInTheDocument();
  });

  it("will not let a person decide their own change", async () => {
    open({ rows: [item({ employee_id: 11 })] }); // the signed-in user in the harness is employee 11
    await userEvent.click(await screen.findByRole("button", { name: /Review name or email change/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/This is your own change/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "Do not approve" })).toBeDisabled();
  });

  it("shows a taken address from the server inside the dialog", async () => {
    open({ decide: () => apiError(409, "email_taken", "That work e-mail is already in use.") });
    await userEvent.click(await screen.findByRole("button", { name: /Review name or email change/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("That work e-mail is already in use.");
  });

  it("says so when nothing is waiting", async () => {
    open({ rows: [] });
    expect(await screen.findByText("Nothing is waiting for a decision.")).toBeInTheDocument();
  });
});
