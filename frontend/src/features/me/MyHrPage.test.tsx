import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { MyHrPage } from "./MyHrPage";
import { apiError, renderMe, type Call } from "./testHarness";
import { me } from "./testData";
import type { EssMe } from "@/services/hr/ess";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const REQUESTS = [
  { id: 31, definition_key: "leave_request", definition_name: "Leave request", category: "leave", title: "Annual leave 7 to 11 Dec", state: "pending_approval", requester_name: "Ayla Demir", created_at: "2026-11-20T09:00:00Z", updated_at: "2026-11-20T09:00:00Z", current_task: "Line manager approval" },
  { id: 30, definition_key: "leave_request", definition_name: "Leave request", category: "leave", title: "Old request", state: "approved", requester_name: "Ayla Demir", created_at: "2026-10-01T09:00:00Z", updated_at: "2026-10-02T09:00:00Z", current_task: null },
];

function open(summary: EssMe, extra?: (c: Call) => unknown) {
  return renderMe(<Route path="/" element={<MyHrPage />} />, {
    handler: (c) => {
      const p = c.url.pathname;
      if (p === "/api/v1/hr/me") return summary;
      if (p === "/api/v1/workflows/requests/mine") return REQUESTS;
      if (p === "/api/v1/notifications") return { items: [], unread: 0 };
      return extra?.(c) ?? null;
    },
  });
}

describe("MyHrPage", () => {
  it("renders summary sections, one under the other", async () => {
    open(me());
    expect(await screen.findByRole("heading", { level: 1, name: "My HR" })).toBeInTheDocument();
    for (const name of ["Your job and contract", "Contact details", "Leave balances", "This week", "Latest payslip", "Open requests"]) {
      expect(await screen.findByRole("heading", { level: 2, name })).toBeInTheDocument();
    }
    expect(screen.queryByRole("heading", { name: "Needs your attention" })).not.toBeInTheDocument();
    expect(screen.getByText("Mert Kaya, Engineering Manager")).toBeInTheDocument();
    expect(screen.getByText("+90 533 269 2944")).toBeInTheDocument();
    expect(screen.getByText("Not set")).toBeInTheDocument(); // no emergency contact yet
    expect(screen.getByText("10 of 14 days left")).toBeInTheDocument();
    expect(screen.getByText("7 of 10 days left")).toBeInTheDocument();
    expect(screen.getByText("2026-10")).toBeInTheDocument();
    expect(screen.getByText(/Fictional demo data/)).toBeInTheDocument();
    expect(screen.getByText("No hours yet")).toBeInTheDocument();
  });

  it("offers leave and HR requests as links into the request forms", async () => {
    open(me());
    expect(await screen.findByRole("link", { name: "Request leave" })).toHaveAttribute("href", "/requests/new/leave_request");
    expect(screen.getByRole("link", { name: "Ask HR for a change" })).toHaveAttribute("href", "/requests/new/general_request");
    expect(screen.queryByRole("button", { name: /Send this week's hours/ })).not.toBeInTheDocument();
  });

  it("puts alerts first, each with a pill that has text", async () => {
    open(
      me({
        alerts: [
          { kind: "qualification_expired", severity: "critical", subject: "Fire marshal", due_date: "2026-11-19", days_left: -5, path: "/me/documents" },
          { kind: "bank_change_pending", severity: "info", subject: "Bank account change", due_date: null, days_left: null, path: "/me/profile" },
        ],
      }),
    );
    const section = (await screen.findByRole("heading", { name: "Needs your attention" })).closest("section")!;
    expect(within(section).getByText("Expired")).toBeInTheDocument();
    expect(within(section).getByText(/Fire marshal expired on 19 Nov 2026/)).toBeInTheDocument();
    expect(within(section).getByText("Waiting for HR")).toBeInTheDocument();
    expect(within(section).getByRole("link", { name: /Open documents/ })).toHaveAttribute("href", "/me/documents");
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings[0]).toBe("Needs your attention");
  });

  it("lists waiting items from Module 1 next to open Module 4 requests, and hides finished ones", async () => {
    open(me({ open_items: [{ kind: "bank_change", label: "Bank account change", status: "pending", since: "2026-11-24T09:00:00Z", path: "/me/profile" }] }));
    expect(await screen.findByRole("link", { name: "Annual leave 7 to 11 Dec" })).toHaveAttribute("href", "/requests/31");
    expect(screen.getByRole("link", { name: "Bank account change" })).toHaveAttribute("href", "/me/profile");
    expect(screen.queryByText("Old request")).not.toBeInTheDocument();
    expect(screen.getByText(/now with Line manager approval/)).toBeInTheDocument();
  });

  it("says nothing is waiting when both lists are empty", async () => {
    renderMe(<Route path="/" element={<MyHrPage />} />, {
      handler: (c) => (c.url.pathname === "/api/v1/hr/me" ? me() : c.url.pathname === "/api/v1/workflows/requests/mine" ? [] : { items: [], unread: 0 }),
    });
    expect(await screen.findByText("Nothing is waiting on anyone.")).toBeInTheDocument();
  });

  it("sends the week's hours only after the person confirms", async () => {
    const { writes } = open(
      me({
        week: { ...me().week, status: "draft", timesheet_id: 9, total_minutes: 360, can_submit: true },
        shortcuts: me().shortcuts.map((s) => (s.key === "submit_timesheet" ? { ...s, enabled: true } : s)),
      }),
      (c) => (c.url.pathname === "/api/v1/hr/time/timesheets/9/submit" ? { ok: true } : null),
    );
    await userEvent.click(await screen.findByRole("button", { name: /Send this week's hours/ }));
    const dialog = await screen.findByRole("dialog", { name: "Send this week's hours?" });
    expect(within(dialog).getByText(/6 h/)).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Send hours" }));
    await vi.waitFor(() => expect(writes().map((c) => c.url.pathname)).toEqual(["/api/v1/hr/time/timesheets/9/submit"]));
    expect(await screen.findByText("Hours sent")).toBeInTheDocument();
  });

  it("shows a loading state while the summary is on its way", () => {
    renderMe(<Route path="/" element={<MyHrPage />} />, { handler: () => new Promise(() => {}) });
    expect(screen.getByLabelText("Loading My HR")).toHaveAttribute("aria-busy", "true");
  });

  it("shows an error state with a retry when the summary fails", async () => {
    let fail = true;
    renderMe(<Route path="/" element={<MyHrPage />} />, {
      handler: (c) => {
        if (c.url.pathname === "/api/v1/hr/me") return fail ? apiError(500, "internal_error", "An unexpected error occurred.") : me();
        return c.url.pathname === "/api/v1/workflows/requests/mine" ? [] : { items: [], unread: 0 };
      },
    });
    expect(await screen.findByText("This didn't load")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Your job and contract" })).toBeInTheDocument();
  });

  it("explains a missing employee record", async () => {
    renderMe(<Route path="/" element={<MyHrPage />} />, { handler: () => apiError(404, "no_employee_record", "You have no employee record.") });
    expect(await screen.findByText("You have no employee record.")).toBeInTheDocument();
  });

  it("marks every touch target for 44 px on a phone", async () => {
    open(me());
    let node: HTMLElement | null = await screen.findByRole("heading", { level: 1 });
    while (node && !node.className.includes("max-sm:[&_button]:min-h-[44px]")) node = node.parentElement;
    expect(node).not.toBeNull();
    expect(node!.className).toContain("max-sm:[&_a]:min-h-[44px]");
    expect(node!.className).toContain("max-sm:[&_input:not([type=file])]:min-h-[44px]");
  });

  it("makes list links boxes, so the 44 px minimum height applies to them on a phone", async () => {
    // min-height has no effect on an inline <a>; the e2e run measured these links at 19 px.
    const note = { id: 1, title: "Mert Kaya recognised you", body: "Thanks.", link: "/recognition", created_at: "2026-11-20T09:00:00Z", read: false };
    renderMe(<Route path="/" element={<MyHrPage />} />, {
      handler: (c) => {
        const p = c.url.pathname;
        if (p === "/api/v1/hr/me") return me();
        if (p === "/api/v1/workflows/requests/mine") return REQUESTS;
        if (p === "/api/v1/notifications") return { items: [note], unread: 1 };
        return null;
      },
    });
    expect(await screen.findByRole("link", { name: "Annual leave 7 to 11 Dec" })).toHaveClass("inline-flex");
    expect(await screen.findByRole("link", { name: "Mert Kaya recognised you" })).toHaveClass("inline-flex");
  });
});
