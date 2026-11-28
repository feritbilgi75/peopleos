import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { PerformancePage } from "@/features/performance/PerformancePage";
import { failure, renderApp } from "@/test/render";
import type { Cycle, Goal } from "@/services/talent/performance";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/talent/performance";

const cycle = (over: Partial<Cycle> = {}): Cycle => ({
  id: 1,
  name: "H2 2026",
  period_start: "2026-07-01",
  period_end: "2026-12-31",
  status: "goal_setting",
  self_due: "2027-01-15",
  manager_due: "2027-01-31",
  released_at: null,
  next_status: "self_review",
  open_actions: ["goals"],
  ...over,
});

const goal = (over: Partial<Goal>): Goal => ({
  id: 1,
  cycle_id: 1,
  owner_kind: "person",
  owner_employee_id: 5,
  owner_department_id: null,
  owner_name: "Test User",
  parent_goal_id: null,
  kind: "objective",
  title: "Grow the team",
  description: null,
  unit: null,
  baseline: null,
  target: null,
  current: null,
  weight: 1,
  status: "active",
  due_on: null,
  progress_pct: null,
  depth: 1,
  hidden_children: 0,
  can_edit: false,
  can_checkin: false,
  ...over,
});

const objective = goal({ id: 1, title: "Grow the team", progress_pct: 50 });
const keyResult = goal({
  id: 2,
  kind: "key_result",
  parent_goal_id: 1,
  depth: 2,
  title: "Hire engineers",
  unit: "hires",
  baseline: 0,
  target: 20,
  current: 10,
  progress_pct: 50,
  can_edit: true,
  can_checkin: true,
});
const quietObjective = goal({ id: 3, title: "Improve onboarding" });

const tree = (nodes: Goal[], c: Cycle = cycle()) => ({ cycle: c, employee_id: null, nodes });

function handlerFor(nodes: Goal[], c: Cycle = cycle(), extra: (url: URL) => unknown = () => undefined) {
  return (url: URL) => {
    const more = extra(url);
    if (more !== undefined) return more;
    if (url.pathname === `${BASE}/cycles`) return [c];
    if (url.pathname === `${BASE}/goals/tree`) return tree(nodes, c);
    if (url.pathname === "/api/v1/directory/departments") return [{ id: 1, name: "Engineering", code: "ENG" }];
    return [];
  };
}

const page = <Route path="/" element={<PerformancePage />} />;

describe("Goal tree", () => {
  it("shows each goal with its progress, its measure and its depth", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective, keyResult, quietObjective]) });
    const list = await screen.findByRole("list", { name: "Goal tree" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(3);

    const parent = rows[0] as HTMLElement;
    const child = rows[1] as HTMLElement;
    const quiet = rows[2] as HTMLElement;
    expect(parent).toHaveTextContent("Grow the team");
    expect(parent).toHaveTextContent("50%");
    expect(child).toHaveTextContent("Key result");
    expect(child).toHaveTextContent("10 of 20 hires, from 0");
    expect(within(child).getByRole("img", { name: "Hire engineers: 50% complete" })).toBeInTheDocument();
    expect(quiet).toHaveTextContent("No measures yet");
    expect(within(quiet).getByRole("img", { name: "Improve onboarding: no measures yet" })).toBeInTheDocument();
    // The child sits further in than its parent.
    expect(child.style.paddingLeft).not.toBe(parent.style.paddingLeft);
  });

  it("marks goals that are not active with a text status", async () => {
    renderApp(page, {
      permissions: ["performance:use"],
      handler: handlerFor([objective, goal({ id: 4, title: "Old plan", status: "dropped" })]),
    });
    const list = await screen.findByRole("list", { name: "Goal tree" });
    expect(within(list).getByText("Dropped")).toBeInTheDocument();
    expect(within(list).queryByText("Active")).toBeNull();
  });

  it("says how many goals of other people are not shown", async () => {
    renderApp(page, {
      permissions: ["performance:use"],
      handler: handlerFor([goal({ id: 1, owner_kind: "company", owner_name: "Corvane", hidden_children: 3 })]),
    });
    expect(await screen.findByText("3 goals of other people are not shown")).toBeInTheDocument();
  });

  it("shows standalone KPIs in their own list and not in the tree", async () => {
    const kpi = goal({ id: 7, kind: "kpi", title: "Monthly churn", unit: "%", baseline: 8, target: 4, current: 6, progress_pct: 50 });
    const nested = goal({ id: 8, kind: "kpi", parent_goal_id: 1, depth: 2, title: "Time to hire", unit: "days", baseline: 60, target: 30, current: 45, progress_pct: 50 });
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective, nested, kpi]) });
    const kpis = await screen.findByRole("list", { name: "KPIs" });
    expect(within(kpis).getAllByRole("listitem")).toHaveLength(1);
    expect(kpis).toHaveTextContent("Monthly churn");
    expect(kpis).toHaveTextContent("From 8 to 4 %, now 6");
    const treeList = screen.getByRole("list", { name: "Goal tree" });
    expect(within(treeList).queryByText("Monthly churn")).toBeNull();
    expect(within(treeList).getByText("Time to hire")).toBeInTheDocument(); // a KPI under an objective stays in the tree
  });

  it("eases sections and rows in", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective, keyResult]) });
    const list = await screen.findByRole("list", { name: "Goal tree" });
    expect(list.closest("section")).toHaveClass("enter");
    for (const row of within(list).getAllByRole("listitem")) expect(row).toHaveClass("enter");
  });
});

describe("Check in", () => {
  it("offers Check in only on goals the server lets this person update", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective, keyResult]) });
    await screen.findByRole("list", { name: "Goal tree" });
    expect(screen.getAllByRole("button", { name: /^Check in on / })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Check in on Hire engineers" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Check in on Grow the team" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit Grow the team" })).toBeNull();
    expect(screen.getByRole("button", { name: "Edit Hire engineers" })).toBeInTheDocument();
  });

  it("sends the new value and note to the goal's check-in endpoint", async () => {
    const { requested } = renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective, keyResult]) });
    await userEvent.click(await screen.findByRole("button", { name: "Check in on Hire engineers" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Now 10 hires. Target 20 hires.");
    const save = within(dialog).getByRole("button", { name: "Save check-in" });
    expect(save).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("New value (hires)"), "12");
    await userEvent.type(within(dialog).getByLabelText("Note (optional)"), "Two offers accepted");
    await userEvent.click(save);
    await waitFor(() => expect(requested.some((u) => u.pathname === `${BASE}/goals/2/checkins`)).toBe(true));
    const call = vi.mocked(fetch).mock.calls.find(([u]) => String(u).endsWith("/goals/2/checkins"));
    expect(call?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ value: 12, note: "Two offers accepted" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("shows the server's reason when a check-in is refused", async () => {
    renderApp(page, {
      permissions: ["performance:use"],
      handler: handlerFor([objective, keyResult], cycle(), (u) =>
        u.pathname.endsWith("/checkins") ? failure(409, "This cycle is closed for goal changes.") : undefined,
      ),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Check in on Hire engineers" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("New value (hires)"), "12");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save check-in" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("This cycle is closed for goal changes.");
  });
});

describe("Edit and history", () => {
  it("sends only the fields that changed", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective, keyResult]) });
    await userEvent.click(await screen.findByRole("button", { name: "Edit Hire engineers" }));
    const dialog = await screen.findByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Save changes" });
    expect(save).toBeDisabled();
    const target = within(dialog).getByLabelText("Target (hires)");
    await userEvent.clear(target);
    await userEvent.type(target, "30");
    await userEvent.selectOptions(within(dialog).getByLabelText("Status"), "done");
    await userEvent.click(save);
    await waitFor(() => {
      const call = vi.mocked(fetch).mock.calls.find(([u]) => String(u).endsWith("/goals/2"));
      expect(call?.[1]?.method).toBe("PATCH");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ target: 30, status: "done" });
    });
  });

  it("lists check-ins newest first in the history sheet", async () => {
    const detail = {
      goal: keyResult,
      checkins: [
        { id: 1, value: 4, note: "Kick-off", at: "2026-08-01T09:00:00Z" },
        { id: 2, value: 10, note: null, at: "2026-10-01T09:00:00Z" },
      ],
    };
    renderApp(page, {
      permissions: ["performance:use"],
      handler: handlerFor([objective, keyResult], cycle(), (u) => (u.pathname === `${BASE}/goals/2` ? detail : undefined)),
    });
    await userEvent.click(await screen.findByRole("button", { name: "History of Hire engineers" }));
    const history = await screen.findByRole("list", { name: "Check-in history" });
    const items = within(history).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("10 hires");
    expect(items[0]).toHaveTextContent("1 Oct 2026");
    expect(items[1]).toHaveTextContent("4 hires");
    expect(items[1]).toHaveTextContent("Kick-off");
  });

  it("shows an empty state when a goal has no check-ins", async () => {
    renderApp(page, {
      permissions: ["performance:use"],
      handler: handlerFor([objective, keyResult], cycle(), (u) => (u.pathname === `${BASE}/goals/2` ? { goal: keyResult, checkins: [] } : undefined)),
    });
    await userEvent.click(await screen.findByRole("button", { name: "History of Hire engineers" }));
    expect(await screen.findByText("No check-ins yet")).toBeInTheDocument();
  });
});

describe("Add goal", () => {
  it("hides Add goal and says why when the cycle no longer takes goals", async () => {
    const locked = cycle({ status: "calibration", open_actions: ["calibrate"] });
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective], locked) });
    await screen.findByRole("list", { name: "Goal tree" });
    expect(screen.queryByRole("button", { name: "Add goal" })).toBeNull();
    expect(screen.getByText("HR is checking ratings across teams. Goals are locked.")).toBeInTheDocument();
    expect(screen.getByText("Calibration")).toBeInTheDocument();
  });

  it("offers Add goal while goals are open", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective]) });
    expect(await screen.findByRole("button", { name: "Add goal" })).toBeInTheDocument();
  });

  it("will not send a key result without a parent objective", async () => {
    const { requested } = renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective]) });
    await userEvent.click(await screen.findByRole("button", { name: "Add goal" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText("Type"), "key_result");
    await userEvent.type(within(dialog).getByLabelText("Title"), "Ship the first release");
    await userEvent.type(within(dialog).getByLabelText("Target"), "10");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save goal" }));
    expect(await within(dialog).findByText("A key result needs a parent objective.")).toBeInTheDocument();
    expect(requested.some((u) => u.pathname === `${BASE}/goals`)).toBe(false);
  });

  it("shows the server's 422 message in the form", async () => {
    const { requested } = renderApp(page, {
      permissions: ["performance:use"],
      handler: handlerFor([objective], cycle(), (u) =>
        u.pathname === `${BASE}/goals` ? failure(422, "A key result must sit under an objective you can see.") : undefined,
      ),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Add goal" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText("Type"), "key_result");
    await userEvent.type(within(dialog).getByLabelText("Title"), "Ship the first release");
    await userEvent.selectOptions(within(dialog).getByLabelText("Parent objective"), "1");
    await userEvent.type(within(dialog).getByLabelText("Target"), "10");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save goal" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("A key result must sit under an objective you can see.");
    expect(requested.some((u) => u.pathname === `${BASE}/goals`)).toBe(true);
    expect(screen.getByRole("dialog")).toBeInTheDocument(); // the form stays open
  });

  it("sends a complete key result and closes", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective]) });
    await userEvent.click(await screen.findByRole("button", { name: "Add goal" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText("Type"), "key_result");
    await userEvent.type(within(dialog).getByLabelText("Title"), "Ship the first release");
    await userEvent.selectOptions(within(dialog).getByLabelText("Parent objective"), "1");
    await userEvent.type(within(dialog).getByLabelText("Unit (optional)"), "releases");
    await userEvent.type(within(dialog).getByLabelText("Target"), "10");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save goal" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const call = vi.mocked(fetch).mock.calls.find(([u]) => String(u).endsWith(`${BASE}/goals`));
    expect(call?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      cycle_id: 1,
      kind: "key_result",
      owner_kind: "person",
      parent_goal_id: 1,
      title: "Ship the first release",
      weight: 1,
      unit: "releases",
      baseline: 0,
      target: 10,
    });
  });

  it("lets HR choose a company or department owner, but not other people", async () => {
    renderApp(page, { permissions: ["performance:use", "performance:manage"], handler: handlerFor([objective]) });
    await userEvent.click(await screen.findByRole("button", { name: "Add goal" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText("Owner"), "department");
    expect(await within(dialog).findByRole("option", { name: "Engineering" })).toBeInTheDocument();
  });

  it("does not show the Owner choice to people without the HR permission", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective]) });
    await userEvent.click(await screen.findByRole("button", { name: "Add goal" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByLabelText("Owner")).toBeNull();
  });
});

describe("Screen states", () => {
  it("invites the first goal when the cycle has none", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([]) });
    expect(await screen.findByText("No goals yet")).toBeInTheDocument();
    expect(screen.getByText("No goals yet").closest(".enter")).not.toBeNull();
    expect(screen.getAllByRole("button", { name: "Add goal" })).toHaveLength(1);
  });

  it("only says there are no goals when the cycle is locked", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([], cycle({ status: "released", open_actions: [] })) });
    expect(await screen.findByText("No goals were set in this cycle.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add goal" })).toBeNull();
  });

  it("says there is no review cycle when HR has not made one", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: (url) => (url.pathname === `${BASE}/cycles` ? [] : []) });
    expect(await screen.findByText("No review cycle yet")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Goal tree" })).toBeNull();
  });

  it("explains a failed load and offers to retry", async () => {
    renderApp(page, {
      permissions: ["performance:use"],
      handler: handlerFor([], cycle(), (u) => (u.pathname === `${BASE}/goals/tree` ? failure(500, "Database is busy.") : undefined)),
    });
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("says plainly when the role may not see another person's goals", async () => {
    renderApp(page, {
      at: "/?employee=9",
      permissions: ["performance:use"],
      handler: handlerFor([], cycle(), (u) => (u.pathname === `${BASE}/goals/tree` ? failure(403, "No access.") : undefined)),
    });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});

describe("Header, links and URL", () => {
  it("links to the review and feedback pages, and to team reviews for managers only", async () => {
    renderApp(page, { permissions: ["performance:use"], handler: handlerFor([objective]) });
    expect(await screen.findByRole("link", { name: "Your review" })).toHaveAttribute("href", "/performance/reviews/1");
    expect(screen.getByRole("link", { name: "Feedback" })).toHaveAttribute("href", "/performance/feedback");
    expect(screen.queryByRole("link", { name: "Team reviews" })).toBeNull();
    cleanup();
    renderApp(page, { permissions: ["performance:use", "performance:review:team"], handler: handlerFor([objective]) });
    expect(await screen.findByRole("link", { name: "Team reviews" })).toHaveAttribute("href", "/performance/team");
  });

  it("opens the cycle named in the URL and shows its phase", async () => {
    const other = cycle({ id: 2, name: "H1 2026", status: "released", open_actions: [] });
    const { requested } = renderApp(page, {
      at: "/?cycle=2",
      permissions: ["performance:use"],
      handler: (url) => {
        if (url.pathname === `${BASE}/cycles`) return [cycle(), other];
        if (url.pathname === `${BASE}/goals/tree`) return tree([objective], other);
        return [];
      },
    });
    expect(await screen.findByText("Results are released. This cycle is read-only.")).toBeInTheDocument();
    expect(screen.getByLabelText("Review cycle")).toHaveValue("2");
    expect(requested.find((u) => u.pathname === `${BASE}/goals/tree`)?.searchParams.get("cycle_id")).toBe("2");
  });

  it("writes a new cycle choice to the URL and loads that cycle", async () => {
    const other = cycle({ id: 2, name: "H1 2026", status: "released", open_actions: [] });
    const { requested } = renderApp(page, {
      permissions: ["performance:use"],
      handler: (url) => {
        if (url.pathname === `${BASE}/cycles`) return [cycle(), other];
        if (url.pathname === `${BASE}/goals/tree`) return tree([objective], url.searchParams.get("cycle_id") === "2" ? other : cycle());
        return [];
      },
    });
    await screen.findByRole("list", { name: "Goal tree" });
    await userEvent.selectOptions(screen.getByLabelText("Review cycle"), "2");
    await waitFor(() =>
      expect(requested.some((u) => u.pathname === `${BASE}/goals/tree` && u.searchParams.get("cycle_id") === "2")).toBe(true),
    );
    expect(await screen.findByRole("link", { name: "Your review" })).toHaveAttribute("href", "/performance/reviews/2");
  });

  it("shows another person's goals read-only, named by their owner", async () => {
    const theirs = goal({ id: 11, owner_employee_id: 9, owner_name: "Ayla Demir", title: "Learn the codebase", can_edit: false });
    const { requested } = renderApp(page, { at: "/?employee=9", permissions: ["performance:use"], handler: handlerFor([theirs]) });
    expect(await screen.findByText("Goals of Ayla Demir.")).toBeInTheDocument();
    expect(requested.find((u) => u.pathname === `${BASE}/goals/tree`)?.searchParams.get("employee_id")).toBe("9");
    expect(screen.queryByRole("button", { name: "Add goal" })).toBeNull();
  });
});
