import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ReviewCyclesAdminPage } from "@/features/performance/ReviewCyclesAdminPage";
import { failure, renderApp, type Handler } from "@/test/render";
import type { Cycle, OverviewRow } from "@/services/talent/performance";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/talent/performance";

/** The method of the request being answered right now (the stub records the call first). */
const methodNow = () => (vi.mocked(fetch).mock.calls.at(-1)?.[1]?.method ?? "GET").toString();

function posted(path: string): unknown[] {
  return vi
    .mocked(fetch)
    .mock.calls.filter(([url, init]) => new URL(String(url), "http://localhost").pathname === path && init?.method === "POST")
    .map(([, init]) => JSON.parse(String(init?.body)));
}

const cycle = (over: Partial<Cycle> = {}): Cycle => ({
  id: 4,
  name: "2026 annual review",
  period_start: "2026-01-01",
  period_end: "2026-12-31",
  status: "self_review",
  self_due: "2026-12-10",
  manager_due: "2026-12-20",
  released_at: null,
  next_status: "manager_review",
  open_actions: ["goal_setting", "self_review"],
  ...over,
});

const row = (over: Partial<OverviewRow> = {}): OverviewRow => ({
  employee_id: 9,
  employee_name: "Ayla Demir",
  job_title: "Analyst",
  department_name: "Finance",
  self_status: "submitted",
  manager_status: "draft",
  manager_overall: null,
  calibrated_overall: null,
  final_overall: null,
  can_calibrate: false,
  ...over,
});

const overview = (rows: OverviewRow[], over: object = {}) => ({ cycle: cycle(), items: rows, total: rows.length, limit: 25, offset: 0, ...over });

function stub(extra: Handler = () => undefined, cycles: Cycle[] = [cycle()]): Handler {
  return (url) => {
    const special = extra(url);
    if (special !== undefined) return special;
    if (url.pathname === `${BASE}/cycles`) return cycles;
    if (url.pathname.startsWith(`${BASE}/reviews/`)) return overview([row()]);
    if (url.pathname === "/api/v1/directory/departments") return [{ id: 2, name: "Finance" }, { id: 3, name: "Engineering" }];
    return [];
  };
}

const page = (handler: Handler) =>
  renderApp(<Route path="/" element={<ReviewCyclesAdminPage />} />, { permissions: ["performance:manage"], handler });

describe("Cycle list", () => {
  it("shows each cycle with its status in words, its hint, its dates and the next step", async () => {
    page(
      stub(undefined, [
        cycle(),
        cycle({ id: 3, name: "Draft cycle", status: "draft", next_status: "goal_setting", self_due: "2027-03-01", manager_due: "2027-03-15" }),
        cycle({ id: 2, name: "2025 annual review", status: "released", next_status: null }),
      ]),
    );
    const list = await screen.findByRole("list", { name: "Review cycles" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    const open = items[0]!;
    expect(within(open).getByText("Self reviews open")).toBeInTheDocument();
    expect(within(open).getByText("Write your self review. Goals and check-ins stay open.")).toBeInTheDocument();
    expect(open).toHaveTextContent("1 Jan 2026 to 31 Dec 2026");
    expect(open).toHaveTextContent("Self reviews due 10 Dec 2026");
    expect(open).toHaveTextContent("Manager reviews due 20 Dec 2026");
    expect(within(open).getByRole("button", { name: /^Open manager reviews/ })).toBeInTheDocument();
    expect(within(items[1]!).getByText("Draft")).toBeInTheDocument();
    expect(within(items[1]!).getByText("HR has not opened this cycle yet.")).toBeInTheDocument();
    expect(within(items[1]!).getByRole("button", { name: /^Open for goal setting/ })).toBeInTheDocument();
    // A released cycle has no next step.
    expect(within(items[2]!).getByText("Released")).toBeInTheDocument();
    expect(within(items[2]!).queryByRole("button")).toBeNull();
    expect(items.every((li) => li.classList.contains("enter"))).toBe(true);
  });

  it("asks before moving a cycle on, and sends the next phase after the answer", async () => {
    page(stub((url) => (url.pathname === `${BASE}/cycles/4/status` ? cycle({ status: "manager_review", next_status: "calibration" }) : undefined)));
    await userEvent.click(await screen.findByRole("button", { name: "Open manager reviews for 2026 annual review" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/moves to "Manager reviews open"\. Phases only move forward\./)).toBeInTheDocument();
    expect(posted(`${BASE}/cycles/4/status`)).toHaveLength(0); // nothing sent before the answer
    await userEvent.click(within(dialog).getByRole("button", { name: "Open manager reviews" }));
    await waitFor(() => expect(posted(`${BASE}/cycles/4/status`)).toEqual([{ status: "manager_review" }]));
  });

  it("warns that releasing is final and sends released only after the confirmation", async () => {
    page(
      stub(
        (url) => (url.pathname === `${BASE}/cycles/4/status` ? cycle({ status: "released", next_status: null }) : undefined),
        [cycle({ status: "calibration", next_status: "released" })],
      ),
    );
    await userEvent.click(await screen.findByRole("button", { name: "Release results for 2026 annual review" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Ratings become final and employees can read their results/)).toBeInTheDocument();
    expect(within(dialog).getByText(/You cannot undo this/)).toBeInTheDocument();

    // Cancel sends nothing.
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posted(`${BASE}/cycles/4/status`)).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Release results for 2026 annual review" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Release results" }));
    await waitFor(() => expect(posted(`${BASE}/cycles/4/status`)).toEqual([{ status: "released" }]));
  });

  it("shows the server message when the phase has already changed", async () => {
    page(stub((url) => (url.pathname === `${BASE}/cycles/4/status` ? failure(409, "This cycle is not in that phase any more.") : undefined)));
    await userEvent.click(await screen.findByRole("button", { name: /^Open manager reviews/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Open manager reviews" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("This cycle is not in that phase any more.");
  });

  it("explains an empty list, a failed load and the loading state", async () => {
    page(stub(undefined, []));
    expect(document.querySelector(".animate-pulse")).not.toBeNull(); // loading skeleton
    expect(await screen.findByText("No review cycles yet")).toBeInTheDocument();
    cleanup();
    page(stub((url) => (url.pathname === `${BASE}/cycles` ? failure(500, "Database is busy.") : undefined)));
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

describe("New cycle", () => {
  const fill = async (dialog: HTMLElement) => {
    await userEvent.type(within(dialog).getByLabelText("Name"), "2027 annual review");
    fireEvent.change(within(dialog).getByLabelText("Period starts"), { target: { value: "2027-01-01" } });
    fireEvent.change(within(dialog).getByLabelText("Period ends"), { target: { value: "2026-12-31" } });
    fireEvent.change(within(dialog).getByLabelText("Self reviews due"), { target: { value: "2027-12-10" } });
    fireEvent.change(within(dialog).getByLabelText("Manager reviews due"), { target: { value: "2027-12-20" } });
  };

  it("shows the server message when the dates do not fit, and keeps what was typed", async () => {
    page(
      stub((url) =>
        url.pathname === `${BASE}/cycles` && methodNow() === "POST" ? failure(422, "The period must end after it starts.") : undefined,
      ),
    );
    await userEvent.click(await screen.findByRole("button", { name: "New cycle" }));
    const dialog = await screen.findByRole("dialog");
    const create = within(dialog).getByRole("button", { name: "Create cycle" });
    expect(create).toBeDisabled(); // nothing filled in yet
    await fill(dialog);
    expect(create).toBeEnabled();
    await userEvent.click(create);
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("The period must end after it starts.");
    expect(posted(`${BASE}/cycles`)).toEqual([
      { name: "2027 annual review", period_start: "2027-01-01", period_end: "2026-12-31", self_due: "2027-12-10", manager_due: "2027-12-20" },
    ]);
    expect(within(dialog).getByLabelText("Name")).toHaveValue("2027 annual review");
  });

  it("closes and reloads the list after a cycle is created", async () => {
    page(
      stub((url) =>
        url.pathname === `${BASE}/cycles` && methodNow() === "POST" ? cycle({ id: 5, name: "2027 annual review", status: "draft", next_status: "goal_setting" }) : undefined,
      ),
    );
    await userEvent.click(await screen.findByRole("button", { name: "New cycle" }));
    const dialog = await screen.findByRole("dialog");
    await fill(dialog);
    await userEvent.click(within(dialog).getByRole("button", { name: "Create cycle" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posted(`${BASE}/cycles`)).toHaveLength(1);
  });
});

describe("People in a cycle", () => {
  it("links each row to its review, and offers Calibrate where the server allows it", async () => {
    page(
      stub((url) =>
        url.pathname === `${BASE}/reviews/4/all`
          ? overview([
              row(),
              row({ employee_id: 10, employee_name: "Selin Aydin", job_title: "Lead", department_name: "People", manager_status: "submitted", manager_overall: 4, can_calibrate: true }),
              row({ employee_id: 11, employee_name: "Omar Reyes", final_overall: 3, calibrated_overall: 3, manager_overall: 3, manager_status: "submitted" }),
            ])
          : undefined,
      ),
    );
    const open = await screen.findByRole("link", { name: "Open review of Ayla Demir" });
    expect(open).toHaveTextContent("Open");
    expect(open).toHaveAttribute("href", "/performance/reviews/4?employee=9");
    const calibrate = screen.getByRole("link", { name: "Calibrate Selin Aydin" });
    expect(calibrate).toHaveTextContent("Calibrate");
    expect(calibrate).toHaveAttribute("href", "/performance/reviews/4?employee=10");
    expect(screen.queryByRole("link", { name: "Calibrate Ayla Demir" })).toBeNull();

    const table = screen.getByRole("table", { name: "Reviews in 2026 annual review" });
    const ayla = within(table).getByText("Ayla Demir").closest("tr")!;
    expect(within(ayla).getByText("Submitted")).toBeInTheDocument(); // self review, in words
    expect(within(ayla).getByText("Draft saved")).toBeInTheDocument(); // manager review, in words
    expect(within(ayla).getAllByText("No rating yet")).toHaveLength(3);
    const omar = within(table).getByText("Omar Reyes").closest("tr")!;
    expect(within(omar).getAllByText("3 of 5")).toHaveLength(3);
  });

  it("asks the server for the chosen department, name and page", async () => {
    const { requested } = page(
      stub((url) => (url.pathname === `${BASE}/reviews/4/all` ? overview([row()], { total: 60, offset: Number(url.searchParams.get("offset") ?? 0) }) : undefined)),
    );
    await screen.findByRole("link", { name: "Open review of Ayla Demir" });
    const asks = () => requested.filter((u) => u.pathname === `${BASE}/reviews/4/all`);
    expect(asks()[0]!.searchParams.get("limit")).toBe("25");
    expect(screen.getByText("1–25 of 60")).toBeInTheDocument();

    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Department" }), "2");
    await waitFor(() => expect(asks().at(-1)!.searchParams.get("department_id")).toBe("2"));
    await userEvent.type(screen.getByLabelText("Search by name"), "Ayl");
    await waitFor(() => expect(asks().at(-1)!.searchParams.get("q")).toBe("Ayl"));
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() => expect(asks().at(-1)!.searchParams.get("offset")).toBe("25"));
    expect(asks().at(-1)!.searchParams.get("department_id")).toBe("2"); // the filters stay on the next page
  });

  it("says when no one matches, and explains a failed load", async () => {
    page(stub((url) => (url.pathname === `${BASE}/reviews/4/all` ? overview([]) : undefined)));
    expect(await screen.findByText("No one matches these filters.")).toBeInTheDocument();
    cleanup();
    page(stub((url) => (url.pathname === `${BASE}/reviews/4/all` ? failure(500, "Overview is down.") : undefined)));
    expect(await screen.findByText("Overview is down.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("lets the section ease in", async () => {
    page(stub());
    expect((await screen.findByRole("region", { name: "Reviews in this cycle" })).classList.contains("enter")).toBe(true);
  });
});
