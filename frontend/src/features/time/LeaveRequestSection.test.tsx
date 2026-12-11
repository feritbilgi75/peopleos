import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { MyLeavePage } from "@/features/time/MyLeavePage";
import { MyFlexPanel } from "@/features/time/FlexSection";
import { TeamTimePage } from "@/features/time/TeamTimePage";
import { failure, renderApp } from "@/test/render";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ledger = {
  employee_id: 5,
  employee_name: "Test User",
  year: 2026,
  balances: [{ leave_type: "annual", year: 2026, entitled_days: "14.0", used_days: "2.0", remaining_days: "12.0" }],
  entries: [
    { id: 9, leave_type: "annual", delta_days: "-2.0", source: "workflow", reference: null, reason: null, created_at: "2026-11-20T09:00:00Z" },
  ],
};

const leave = (over: Record<string, unknown>) => ({
  id: 1,
  employee_id: 5,
  employee_name: "Test User",
  leave_type: "annual",
  start_date: "2026-12-01",
  end_date: "2026-12-02",
  days: "2",
  note: null,
  status: "pending_approval",
  status_label: "Waiting for approval",
  created_at: "2026-11-20T09:00:00Z",
  updated_at: "2026-11-20T09:00:00Z",
  waiting_on: "Line manager approval",
  decision_note: null,
  can_cancel: true,
  can_decide: false,
  ...over,
});

type FetchCall = [URL | string, RequestInit | undefined];
const calls = () => vi.mocked(fetch).mock.calls as unknown as FetchCall[];
const pathOf = (u: URL | string) => new URL(String(u), "http://localhost").pathname;
const posted = (path: string) => calls().filter(([u, i]) => pathOf(u) === path && i?.method === "POST");
const REQUESTS = "/api/v1/hr/leave/requests";

function leaveScreen(mine: unknown[], onSubmit?: () => unknown) {
  return renderApp(<Route path="/" element={<MyLeavePage />} />, {
    permissions: ["directory:read", "time:record"],
    handler: (url) => {
      if (url.pathname === "/api/v1/hr/leave/5/ledger") return ledger;
      if (url.pathname === REQUESTS && calls().at(-1)?.[1]?.method === "POST") return onSubmit?.() ?? leave({ id: 2 });
      if (url.pathname === REQUESTS) return mine;
      if (url.pathname === "/api/v1/hr/leave/requests/1/cancel") return leave({ status: "cancelled", status_label: "Cancelled", can_cancel: false });
      return [];
    },
  });
}

describe("Request leave from the leave screen", () => {
  it("shows each request with its status and what it means for the balance", async () => {
    leaveScreen([
      leave({ id: 1 }),
      leave({ id: 2, status: "approved", status_label: "Approved", waiting_on: null, can_cancel: false }),
      leave({ id: 3, leave_type: "sick", days: "1", start_date: "2026-12-03", end_date: "2026-12-03", status: "rejected", status_label: "Not approved", waiting_on: null, decision_note: "Release week", can_cancel: false }),
    ]);
    const list = await screen.findByRole("list", { name: "Your leave requests" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent("Waiting for approval");
    expect(rows[0]).toHaveTextContent("Not booked yet");
    expect(rows[0]).toHaveTextContent("2 working days");
    expect(rows[1]).toHaveTextContent("Approved");
    expect(rows[1]).toHaveTextContent("these days are already taken off your balance");
    expect(rows[2]).toHaveTextContent("Not approved");
    expect(rows[2]).toHaveTextContent("Nothing was taken off your balance");
    expect(rows[2]).toHaveTextContent("Release week");
    expect(within(list).getAllByRole("link")[0]).toHaveAttribute("href", "/requests/1");
    expect(within(rows[1]!).queryByRole("button", { name: /Withdraw/ })).toBeNull();
    // Module 1 endpoints only: the screen no longer calls the workflow API directly.
    expect(calls().some(([u]) => pathOf(u).startsWith("/api/v1/workflows"))).toBe(false);
  });

  it("withdraws an open request through the Module 1 cancel endpoint", async () => {
    leaveScreen([leave({ id: 1 })]);
    await userEvent.click(await screen.findByRole("button", { name: /^Withdraw/ }));
    await waitFor(() => expect(posted("/api/v1/hr/leave/requests/1/cancel")).toHaveLength(1));
  });

  it("sends the request to the Module 1 endpoint with an idempotency key", async () => {
    leaveScreen([]);
    expect(await screen.findByText("No leave requests yet")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Request leave" }));
    const dialog = await screen.findByRole("dialog");
    const send = within(dialog).getByRole("button", { name: "Send request" });
    expect(send).toBeDisabled(); // a type and a first day are needed
    await userEvent.selectOptions(within(dialog).getByLabelText("Type of leave"), "annual");
    expect(within(dialog).getByRole("option", { name: "Sick leave" })).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("First day"), "2026-12-21");
    await userEvent.type(within(dialog).getByLabelText("Last day (optional)"), "2026-12-22");
    await userEvent.type(within(dialog).getByLabelText("Note for your manager (optional)"), "Family visit");
    await userEvent.click(send);
    await waitFor(() => expect(posted(REQUESTS)).toHaveLength(1));
    const [, init] = posted(REQUESTS)[0]!;
    expect(JSON.parse(String(init?.body))).toEqual({
      leave_type: "annual",
      start_date: "2026-12-21",
      end_date: "2026-12-22",
      note: "Family visit",
    });
    expect((init?.headers as Record<string, string>)["Idempotency-Key"]).toMatch(/^[0-9a-f]{32}$/);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("uses the first day as the last day when no last day is given", async () => {
    leaveScreen([]);
    await userEvent.click(await screen.findByRole("button", { name: "Request leave" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText("Type of leave"), "sick");
    await userEvent.type(within(dialog).getByLabelText("First day"), "2026-12-21");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send request" }));
    await waitFor(() => expect(posted(REQUESTS)).toHaveLength(1));
    const body = JSON.parse(String(posted(REQUESTS)[0]![1]?.body));
    expect(body).toEqual({ leave_type: "sick", start_date: "2026-12-21", end_date: "2026-12-21" });
  });

  it("shows the server's refusal next to the field and keeps the form open", async () => {
    leaveScreen([], () => new Response(
      JSON.stringify({ error: { code: "invalid_request", message: "This needs 3 working days but you have 1 left.", details: { field: "end_date" } } }),
      { status: 422, headers: { "Content-Type": "application/json" } },
    ));
    await userEvent.click(await screen.findByRole("button", { name: "Request leave" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText("Type of leave"), "annual");
    await userEvent.type(within(dialog).getByLabelText("First day"), "2026-12-21");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send request" }));
    expect(await within(dialog).findByText("This needs 3 working days but you have 1 left.")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

});

describe("Leave approvals on the team time screen", () => {
  function teamScreen(queue: unknown[]) {
    return renderApp(<Route path="/" element={<TeamTimePage />} />, {
      permissions: ["time:approve", "time:record"],
      handler: (url) => {
        if (url.pathname === "/api/v1/hr/leave/approvals") return queue;
        if (url.pathname.startsWith("/api/v1/hr/leave/requests/")) return leave({ status: "approved", status_label: "Approved", can_decide: false });
        if (url.pathname === "/api/v1/hr/time/team") return { week: "2026-W48", week_start: "2026-11-23", week_end: "2026-11-29", rows: [] };
        return [];
      },
    });
  }

  it("approves a request through the Module 1 decide endpoint", async () => {
    teamScreen([leave({ id: 7, employee_name: "Ayla Demir", can_decide: true, can_cancel: false })]);
    const list = await screen.findByRole("list", { name: "Leave requests waiting for a decision" });
    expect(within(list).getByText("Waiting for approval")).toBeInTheDocument(); // status pill has text
    await userEvent.click(within(list).getByRole("button", { name: "Approve Ayla Demir's leave" }));
    await waitFor(() => expect(posted("/api/v1/hr/leave/requests/7/decide")).toHaveLength(1));
    expect(JSON.parse(String(posted("/api/v1/hr/leave/requests/7/decide")[0]![1]?.body))).toEqual({ decision: "approve", note: null });
  });

  it("asks for a reason before rejecting", async () => {
    teamScreen([leave({ id: 7, employee_name: "Ayla Demir", can_decide: true, can_cancel: false })]);
    await userEvent.click(await screen.findByRole("button", { name: "Reject Ayla Demir's leave" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Reject" });
    expect(confirm).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Reason"), "Release week");
    await userEvent.click(confirm);
    await waitFor(() => expect(posted("/api/v1/hr/leave/requests/7/decide")).toHaveLength(1));
    expect(JSON.parse(String(posted("/api/v1/hr/leave/requests/7/decide")[0]![1]?.body))).toEqual({ decision: "reject", note: "Release week" });
  });

  it("shows requests the viewer may not decide without buttons", async () => {
    teamScreen([leave({ id: 8, employee_name: "Ayla Demir", can_decide: false, can_cancel: false })]);
    const list = await screen.findByRole("list", { name: "Leave requests waiting for a decision" });
    expect(within(list).getByText("With Line manager approval")).toBeInTheDocument();
    expect(within(list).queryByRole("button")).toBeNull();
  });
});

describe("End a flexible arrangement", () => {
  const flex = (over: Record<string, unknown>) => ({
    id: 9,
    employee_id: 5,
    employee_name: "Test User",
    kind: "remote_days",
    weekdays: ["MON", "FRI"],
    weekly_hours: null,
    start_date: "2026-12-01",
    end_date: null,
    status: "approved",
    requested_at: "2026-11-20T09:00:00Z",
    decided_at: "2026-11-21T09:00:00Z",
    decision_note: null,
    can_decide: false,
    can_end: true,
    ...over,
  });

  it("asks once, then ends the arrangement through the end endpoint", async () => {
    renderApp(<Route path="/" element={<MyFlexPanel />} />, {
      permissions: ["time:record"],
      handler: (url) => (url.pathname === "/api/v1/hr/flex/9/end" ? flex({ status: "ended", can_end: false }) : [flex({})]),
    });
    await userEvent.click(await screen.findByRole("button", { name: "End Remote days" }));
    expect(posted("/api/v1/hr/flex/9/end")).toHaveLength(0); // nothing happens on the first click
    await userEvent.click(screen.getByRole("button", { name: "End today" }));
    await waitFor(() => expect(posted("/api/v1/hr/flex/9/end")).toHaveLength(1));
  });

  it("offers no end button when the arrangement cannot be ended", async () => {
    renderApp(<Route path="/" element={<MyFlexPanel />} />, {
      permissions: ["time:record"],
      handler: () => [flex({ status: "ended", can_end: false }), flex({ id: 10, status: "requested", can_end: false })],
    });
    expect(await screen.findByText("Ended")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^End / })).toBeNull();
  });

  it("shows the server's message when ending is refused", async () => {
    renderApp(<Route path="/" element={<MyFlexPanel />} />, {
      permissions: ["time:record"],
      handler: (url) => (url.pathname === "/api/v1/hr/flex/9/end" ? failure(409, "This arrangement has already ended.") : [flex({})]),
    });
    await userEvent.click(await screen.findByRole("button", { name: "End Remote days" }));
    await userEvent.click(screen.getByRole("button", { name: "End today" }));
    expect(await screen.findByText("This arrangement has already ended.")).toBeInTheDocument();
  });
});
