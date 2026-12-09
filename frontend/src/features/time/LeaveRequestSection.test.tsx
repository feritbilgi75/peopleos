import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { MyLeavePage } from "@/features/time/MyLeavePage";
import { MyFlexPanel } from "@/features/time/FlexSection";
import { failure, renderApp } from "@/test/render";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const leaveDefinition = {
  key: "leave_request",
  name: "Leave request",
  description: "Book annual, sick or personal leave.",
  category: "leave",
  fields: [
    { name: "leave_type", label: "Type of leave", type: "select", required: true, options: ["annual", "sick", "personal"] },
    { name: "start_date", label: "First day", type: "date", required: true },
    { name: "end_date", label: "Last day", type: "date", required: true },
    { name: "reason", label: "Note for your manager", type: "textarea", required: false },
  ],
  steps: [{ position: 1, name: "Line manager approval", assignee: "manager" }],
  fulfilment_name: null,
  fulfilment_group: null,
};

const ledger = {
  employee_id: 5,
  employee_name: "Test User",
  year: 2026,
  balances: [{ leave_type: "annual", year: 2026, entitled_days: "14.0", used_days: "2.0", remaining_days: "12.0" }],
  entries: [
    { id: 9, leave_type: "annual", delta_days: "-2.0", source: "workflow", reference: null, reason: null, created_at: "2026-11-20T09:00:00Z" },
  ],
};

const instance = (over: Record<string, unknown>) => ({
  id: 1,
  definition_key: "leave_request",
  definition_name: "Leave request",
  category: "leave",
  title: "Annual leave, 2 working days from 24 Nov",
  state: "pending_approval",
  requester_name: "Test User",
  created_at: "2026-11-20T09:00:00Z",
  updated_at: "2026-11-20T09:00:00Z",
  current_task: "Line manager approval",
  ...over,
});

type FetchCall = [URL | string, RequestInit | undefined];
const calls = () => vi.mocked(fetch).mock.calls as unknown as FetchCall[];
const posted = (path: string) => calls().filter(([u, i]) => new URL(String(u), "http://localhost").pathname === path && i?.method === "POST");

function leaveScreen(mine: unknown[], onSubmit?: () => unknown) {
  return renderApp(<Route path="/" element={<MyLeavePage />} />, {
    permissions: ["directory:read"],
    handler: (url) => {
      if (url.pathname === "/api/v1/hr/leave/5/ledger") return ledger;
      if (url.pathname === "/api/v1/workflows/definitions") return [leaveDefinition];
      if (url.pathname === "/api/v1/workflows/requests/mine") return mine;
      if (url.pathname === "/api/v1/workflows/requests") return onSubmit?.() ?? instance({ id: 2 });
      return [];
    },
  });
}

describe("Request leave from the leave screen", () => {
  it("shows each request with its status and what it means for the balance", async () => {
    leaveScreen([
      instance({ id: 1 }),
      instance({ id: 2, state: "approved", title: "Annual leave, 2 working days from 24 Nov", current_task: null }),
      instance({ id: 3, state: "rejected", title: "Sick leave, 1 working day from 3 Dec", current_task: null }),
      instance({ id: 4, category: "document", title: "Employment certificate" }),
    ]);
    const list = await screen.findByRole("list", { name: "Your leave requests" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(3); // the document request is not a leave request
    expect(rows[0]).toHaveTextContent("Waiting for approval");
    expect(rows[0]).toHaveTextContent("Not booked yet");
    expect(rows[1]).toHaveTextContent("Approved");
    expect(rows[1]).toHaveTextContent("these days are already taken off your balance");
    expect(rows[2]).toHaveTextContent("Not approved");
    expect(rows[2]).toHaveTextContent("Nothing was taken off your balance");
    expect(within(list).getAllByRole("link")[0]).toHaveAttribute("href", "/requests/1");
  });

  it("sends the request to the Module 4 endpoint with an idempotency key", async () => {
    leaveScreen([]);
    expect(await screen.findByText("No leave requests yet")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Request leave" }));
    const dialog = await screen.findByRole("dialog");
    const send = within(dialog).getByRole("button", { name: "Send request" });
    expect(send).toBeDisabled(); // a type and a first day are needed
    await userEvent.selectOptions(within(dialog).getByLabelText("Type of leave"), "annual");
    expect(within(dialog).getByRole("option", { name: "Sick leave" })).toBeInTheDocument(); // options come from the request type
    await userEvent.type(within(dialog).getByLabelText("First day"), "2026-12-21");
    await userEvent.type(within(dialog).getByLabelText("Last day (optional)"), "2026-12-22");
    await userEvent.type(within(dialog).getByLabelText("Note for your manager (optional)"), "Family visit");
    await userEvent.click(send);
    await waitFor(() => expect(posted("/api/v1/workflows/requests")).toHaveLength(1));
    const [, init] = posted("/api/v1/workflows/requests")[0]!;
    expect(JSON.parse(String(init?.body))).toEqual({
      definition_key: "leave_request",
      payload: { leave_type: "annual", start_date: "2026-12-21", end_date: "2026-12-22", reason: "Family visit" },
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
    await waitFor(() => expect(posted("/api/v1/workflows/requests")).toHaveLength(1));
    const body = JSON.parse(String(posted("/api/v1/workflows/requests")[0]![1]?.body));
    expect(body.payload).toEqual({ leave_type: "sick", start_date: "2026-12-21", end_date: "2026-12-21" });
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

  it("sends the person to the full form when the request type has extra required fields", async () => {
    renderApp(<Route path="/" element={<MyLeavePage />} />, {
      permissions: ["directory:read"],
      handler: (url) => {
        if (url.pathname === "/api/v1/hr/leave/5/ledger") return ledger;
        if (url.pathname === "/api/v1/workflows/definitions") {
          return [{ ...leaveDefinition, fields: [...leaveDefinition.fields, { name: "cover", label: "Who covers", type: "text", required: true }] }];
        }
        return [];
      },
    });
    expect(await screen.findByRole("link", { name: "Request leave" })).toHaveAttribute("href", "/requests/new/leave_request");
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
