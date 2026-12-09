import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { MyLeavePage } from "@/features/time/MyLeavePage";
import { MyTimePage } from "@/features/time/MyTimePage";
import { TeamTimePage } from "@/features/time/TeamTimePage";
import { WeekDays } from "@/features/time/WeekDays";
import { failure, renderApp } from "@/test/render";
import type { TeamRow, TimeDay, TimesheetWeek } from "@/services/hr/time";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const day = (iso: string, entries: TimeDay["entries"] = []): TimeDay => ({
  day: iso,
  minutes: entries.reduce((n, e) => n + e.minutes, 0),
  entries,
});
const entry = (id: number, iso: string, from: string, to: string | null, minutes: number) => ({
  id,
  work_date: iso,
  clock_in: `${iso}T${from}:00Z`,
  clock_out: to ? `${iso}T${to}:00Z` : null,
  minutes,
  source: "clock",
  is_open: to === null,
});

const DAYS = ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29"];
function week(over: Partial<TimesheetWeek> = {}): TimesheetWeek {
  return {
    employee_id: 5,
    employee_name: "Test User",
    week: "2026-W48",
    week_start: DAYS[0]!,
    week_end: DAYS[6]!,
    status: "draft",
    timesheet_id: 11,
    total_minutes: 564,
    overtime_minutes: 0,
    weekly_limit_minutes: 2700,
    decision_note: null,
    decided_at: null,
    days: DAYS.map((d, i) => (i === 0 ? day(d, [entry(1, d, "09:00", "18:54", 564)]) : day(d))),
    open_entry: null,
    can_edit: true,
    can_submit: true,
    can_decide: false,
    ...over,
  };
}

describe("My time", () => {
  it("shows the clock, the days and the submit button for a draft week", async () => {
    renderApp(<Route path="/" element={<MyTimePage />} />, {
      permissions: ["time:record"],
      handler: (url) => (url.pathname === "/api/v1/hr/time/timesheets/5" ? week() : []),
    });
    expect(await screen.findByText("Not clocked in")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Clock in" })).toBeInTheDocument();
    expect(screen.getByText("09:00 – 18:54")).toBeInTheDocument();
    expect(screen.getAllByText("9 h 24 min").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /Send week for approval/ })).toBeInTheDocument();
    expect(screen.getByText("Draft")).toBeInTheDocument();
    expect(screen.getByText("Not clocked in").closest(".enter")).not.toBeNull(); // sections ease in
  });

  it("shows a running entry and clocks out from the keyboard", async () => {
    const { requested } = renderApp(<Route path="/" element={<MyTimePage />} />, {
      permissions: ["time:record"],
      handler: (url) => {
        if (url.pathname === "/api/v1/hr/time/timesheets/5") {
          return week({ open_entry: entry(2, "2026-11-24", "09:00", null, 0) });
        }
        return [];
      },
    });
    expect(await screen.findByText(/Clocked in since 09:00/)).toBeInTheDocument();
    const out = screen.getByRole("button", { name: "Clock out" });
    out.focus();
    await userEvent.keyboard("{Enter}");
    expect(requested.some((u) => u.pathname === "/api/v1/hr/time/clock-out")).toBe(true);
  });

  it("tells the employee why a week came back and lets them fix it", async () => {
    renderApp(<Route path="/" element={<MyTimePage />} />, {
      permissions: ["time:record"],
      handler: (url) =>
        url.pathname === "/api/v1/hr/time/timesheets/5"
          ? week({ status: "rejected", decision_note: "Friday looks wrong" })
          : [],
    });
    expect(await screen.findByText(/Friday looks wrong/)).toBeInTheDocument();
    expect(screen.getByText("Sent back")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Send week for approval/ })).toBeEnabled();
  });

  it("locks a submitted week and says who it waits for", async () => {
    renderApp(<Route path="/" element={<MyTimePage />} />, {
      permissions: ["time:record"],
      handler: (url) =>
        url.pathname === "/api/v1/hr/time/timesheets/5"
          ? week({ status: "submitted", can_edit: false, can_submit: false })
          : [],
    });
    expect(await screen.findByText(/Waiting for your manager/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add hours/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Send week/ })).toBeNull();
  });

  it("explains a failed load and offers to retry", async () => {
    renderApp(<Route path="/" element={<MyTimePage />} />, {
      permissions: ["time:record"],
      handler: (url) => (url.pathname === "/api/v1/hr/time/timesheets/5" ? failure(500, "Database is busy.") : []),
    });
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

describe("Hours by day", () => {
  it("offers Add hours only for days up to today, and only when editing is allowed", () => {
    const days = DAYS.slice(0, 5).map((d) => day(d));
    const { rerender } = render(<WeekDays days={days} today="2026-11-24" onAdd={() => {}} onDelete={() => {}} />);
    expect(screen.getByRole("button", { name: "Add hours on Monday" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add hours on Tuesday" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add hours on Wednesday" })).toBeNull();
    rerender(<WeekDays days={days} today="2026-11-24" />);
    expect(screen.queryByRole("button", { name: /Add hours/ })).toBeNull();
  });

  it("labels each remove button with its time span and day", async () => {
    const onDelete = vi.fn();
    const days = [day("2026-11-23", [entry(7, "2026-11-23", "09:00", "17:00", 450)])];
    render(<WeekDays days={days} today="2026-11-24" onAdd={() => {}} onDelete={onDelete} />);
    await userEvent.click(screen.getByRole("button", { name: "Remove 09:00 to 17:00 on Monday" }));
    expect(onDelete).toHaveBeenCalledWith(7);
  });
});

const ledger = {
  employee_id: 5,
  employee_name: "Test User",
  year: 2026,
  balances: [
    { leave_type: "annual", year: 2026, entitled_days: "14.0", used_days: "4.0", remaining_days: "10.0" },
    { leave_type: "sick", year: 2026, entitled_days: "10.0", used_days: "0.0", remaining_days: "10.0" },
  ],
  entries: [
    { id: 9, leave_type: "annual", delta_days: "-2.0", source: "workflow", reference: null, reason: null, created_at: "2026-11-20T09:00:00Z" },
    { id: 3, leave_type: "annual", delta_days: "14.0", source: "adjustment", reference: null, reason: "opening balance", created_at: "2026-01-01T00:00:00Z" },
  ],
};

describe("Leave", () => {
  it("lists balances and says where each change came from", async () => {
    renderApp(<Route path="/" element={<MyLeavePage />} />, {
      permissions: ["directory:read"],
      handler: (url) => (url.pathname === "/api/v1/hr/leave/5/ledger" ? ledger : []),
    });
    const balances = await screen.findByRole("list", { name: "Leave balances" });
    expect(within(balances).getByText("Annual leave")).toBeInTheDocument();
    expect(within(balances).getByText("Annual leave").closest("li")).toHaveTextContent("10 left of 14");
    expect(within(balances).getByRole("img", { name: "4 of 14 days used" })).toBeInTheDocument();
    const lines = screen.getByRole("list", { name: "Balance changes" });
    expect(within(lines).getByText("Approved leave request")).toBeInTheDocument();
    expect(within(lines).getByText("−2 days")).toBeInTheDocument();
    expect(within(lines).getByText("HR adjustment: opening balance")).toBeInTheDocument();
    // The request form lives on this screen now; it is covered in LeaveRequestSection.test.tsx.
    expect(screen.queryByRole("link", { name: /Request leave/ })).toBeNull();
  });

  it("shows an empty state when the year has no balances", async () => {
    renderApp(<Route path="/" element={<MyLeavePage />} />, {
      permissions: ["directory:read"],
      handler: (url) => (url.pathname === "/api/v1/hr/leave/5/ledger" ? { ...ledger, balances: [], entries: [] } : []),
    });
    expect(await screen.findByText("No balances for this year")).toBeInTheDocument();
    expect(screen.getByText("No changes yet")).toBeInTheDocument();
  });

  it("says plainly when the role may not read the ledger", async () => {
    renderApp(<Route path="/" element={<MyLeavePage />} />, {
      permissions: ["directory:read"],
      handler: () => failure(403, "You do not have access to this resource."),
    });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});

const row = (over: Partial<TeamRow>): TeamRow => ({
  employee_id: 1,
  employee_name: "Ayla Demir",
  job_title: "Software Engineer",
  status: "submitted",
  timesheet_id: 21,
  total_minutes: 2820,
  overtime_minutes: 120,
  pending_flex: 0,
  can_decide: true,
  ...over,
});

describe("Team time", () => {
  const handler = (url: URL) => {
    if (url.pathname === "/api/v1/hr/time/team") {
      return {
        week: "2026-W48",
        week_start: DAYS[0],
        week_end: DAYS[6],
        rows: [row({}), row({ employee_id: 2, employee_name: "Mert Kaya", timesheet_id: 22, can_decide: false })],
      };
    }
    return [];
  };

  it("offers Approve only where the server says the manager may decide", async () => {
    renderApp(<Route path="/" element={<TeamTimePage />} />, { permissions: ["time:approve"], handler });
    expect(await screen.findByRole("button", { name: "Approve Ayla Demir" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve Mert Kaya" })).toBeNull();
    expect(screen.getByText("Nothing to decide")).toBeInTheDocument(); // no flexible requests
    expect(screen.getAllByText("Waiting for approval").length).toBe(2);
  });

  it("asks for a reason before sending a week back", async () => {
    const { requested } = renderApp(<Route path="/" element={<TeamTimePage />} />, { permissions: ["time:approve"], handler });
    await userEvent.click(await screen.findByRole("button", { name: "Send back Ayla Demir" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Send back" });
    expect(confirm).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Reason"), "Friday hours look wrong");
    expect(confirm).toBeEnabled();
    await userEvent.click(confirm);
    expect(requested.some((u) => u.pathname === "/api/v1/hr/time/timesheets/21/decide")).toBe(true);
  });

  it("makes HR choose a department first", async () => {
    renderApp(<Route path="/" element={<TeamTimePage />} />, {
      permissions: ["time:approve", "time:manage"],
      handler: (url) => (url.pathname === "/api/v1/directory/departments" ? [{ id: 1, name: "Engineering", code: "ENG" }] : handler(url)),
    });
    expect(await screen.findByText("HR sees one department at a time.")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: /Timesheets of your team/ })).toBeNull();
  });
});
