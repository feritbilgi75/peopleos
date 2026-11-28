import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ReviewCyclePage } from "@/features/performance/ReviewCyclePage";
import { TeamReviewsPage } from "@/features/performance/TeamReviewsPage";
import { failure, renderApp } from "@/test/render";
import type { Cycle, EmployeeReview, MyReview, Review, TeamReviewRow } from "@/services/talent/performance";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/talent/performance";

const SCALE = [
  { value: 1, label: "Below expectations" },
  { value: 2, label: "Partly meets expectations" },
  { value: 3, label: "Meets expectations" },
  { value: 4, label: "Exceeds expectations" },
  { value: 5, label: "Outstanding" },
];
const COMPETENCIES = [
  { key: "delivery", label: "Delivery" },
  { key: "collaboration", label: "Collaboration" },
  { key: "ownership", label: "Ownership" },
  { key: "communication", label: "Communication" },
  { key: "growth", label: "Growth" },
];

const cycle = (status: string, openActions: string[] = []): Cycle => ({
  id: 7,
  name: "2026 annual review",
  period_start: "2026-01-01",
  period_end: "2026-12-31",
  status,
  self_due: "2026-12-05",
  manager_due: "2026-12-12",
  released_at: null,
  next_status: null,
  open_actions: openActions,
});

const review = (over: Partial<Review> = {}): Review => ({
  kind: "self",
  status: "submitted",
  ratings: { delivery: 4, collaboration: 3, ownership: 4, communication: 3, growth: 5 },
  overall: 4,
  comments: "Shipped the leave module on time.",
  reviewer_name: "Test User",
  submitted_at: "2026-11-20T09:00:00Z",
  calibrated_overall: null,
  calibration_note: null,
  ...over,
});

const mine = (over: Partial<MyReview> = {}): MyReview => ({
  cycle: cycle("self_review", ["self_review"]),
  competencies: COMPETENCIES,
  scale: SCALE,
  self_review: null,
  manager_review: null,
  result: null,
  goal_progress_pct: 62,
  can_edit: true,
  ...over,
});

const theirs = (over: Partial<EmployeeReview> = {}): EmployeeReview => ({
  cycle: cycle("manager_review", ["manager_review"]),
  employee_id: 5,
  employee_name: "Ayla Demir",
  job_title: "Software Engineer",
  competencies: COMPETENCIES,
  scale: SCALE,
  self_review: null,
  manager_review: null,
  result: null,
  goal_progress_pct: 40,
  can_write_manager_review: true,
  can_calibrate: false,
  ...over,
});

/** The HTTP method of the request being answered right now (the mock records it before it answers). */
const currentMethod = () => ((vi.mocked(fetch).mock.calls.at(-1)?.[1] as RequestInit | undefined)?.method ?? "GET");

/** The method and parsed body of the request whose path ends with `suffix`, or undefined. */
function sent(suffix: string, method: string) {
  const call = vi
    .mocked(fetch)
    .mock.calls.find(([u, init]) => String(u).endsWith(suffix) && (init as RequestInit | undefined)?.method === method);
  const body = (call?.[1] as RequestInit | undefined)?.body;
  return call ? { body: body ? (JSON.parse(String(body)) as Record<string, unknown>) : undefined } : undefined;
}

const PERMS = ["performance:use"];

function renderMine(data: MyReview, handler?: (url: URL) => unknown) {
  return renderApp(<Route path="/reviews/:cycleId" element={<ReviewCyclePage />} />, {
    at: "/reviews/7",
    permissions: PERMS,
    handler: (url) => (handler?.(url) ?? (url.pathname === `${BASE}/reviews/7/self` ? data : [])),
  });
}

function renderTheirs(data: EmployeeReview, handler?: (url: URL) => unknown) {
  return renderApp(<Route path="/reviews/:cycleId" element={<ReviewCyclePage />} />, {
    at: "/reviews/7?employee=5",
    permissions: [...PERMS, "performance:review:team"],
    handler: (url) => (handler?.(url) ?? (url.pathname.startsWith(`${BASE}/reviews/7/employees/5`) ? data : [])),
  });
}

describe("My review: self review form", () => {
  it("shows the form with Save draft, and asks before it submits", async () => {
    renderMine(mine());
    expect(await screen.findByRole("heading", { name: /2026 annual review/ })).toBeInTheDocument();
    expect(screen.getAllByText("Self reviews open").length).toBeGreaterThan(0);
    expect(screen.getByText("Write your self review. Goals and check-ins stay open.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save draft" })).toBeEnabled();
    const submit = screen.getByRole("button", { name: "Submit review" });
    expect(submit).toBeDisabled(); // needs an overall rating
    expect(screen.getByText("Goal progress 62%")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View goals" })).toHaveAttribute("href", "/performance?cycle=7");

    await userEvent.click(screen.getByRole("radio", { name: "Delivery: 5, Outstanding" }));
    await userEvent.click(screen.getByRole("radio", { name: "Overall rating: 4, Exceeds expectations" }));
    await userEvent.type(screen.getByLabelText("Comments"), "Good year");
    expect(submit).toBeEnabled();
    await userEvent.click(submit);

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("You cannot change it after you submit.")).toBeInTheDocument();
    expect(sent("/reviews/7/self", "PUT")).toBeUndefined(); // nothing sent before the confirmation
    await userEvent.click(within(dialog).getByRole("button", { name: "Submit review" }));
    await waitFor(() => expect(sent("/reviews/7/self", "PUT")).toBeDefined());
    expect(sent("/reviews/7/self", "PUT")?.body).toEqual({
      ratings: { delivery: 5 },
      overall: 4,
      comments: "Good year",
      submit: true,
    });
  });

  it("saves a draft without the confirmation", async () => {
    renderMine(mine());
    await userEvent.click(await screen.findByRole("radio", { name: "Growth: 3, Meets expectations" }));
    await userEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(sent("/reviews/7/self", "PUT")).toBeDefined());
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(sent("/reviews/7/self", "PUT")?.body).toEqual({ ratings: { growth: 3 }, overall: null, comments: null, submit: false });
  });

  it("shows the server's reason when the review cannot be saved", async () => {
    renderMine(mine(), (url) => {
      if (url.pathname !== `${BASE}/reviews/7/self`) return [];
      return currentMethod() === "PUT" ? failure(409, "Self reviews are not open right now.") : mine();
    });
    await userEvent.click(await screen.findByRole("button", { name: "Save draft" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Self reviews are not open right now.");
  });

  it("starts from the saved draft", async () => {
    renderMine(mine({ self_review: review({ status: "draft", overall: 3, comments: "Half done", submitted_at: null }) }));
    expect(await screen.findByLabelText("Comments")).toHaveValue("Half done");
    expect(screen.getByRole("radio", { name: "Overall rating: 3, Meets expectations" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Delivery: 4, Exceeds expectations" })).toBeChecked();
  });

  it("explains that self reviews open later", async () => {
    renderMine(mine({ cycle: cycle("goal_setting"), can_edit: false }));
    expect(await screen.findByText("Self reviews open later")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
  });
});

describe("My review: after submitting", () => {
  it("is read-only and says the manager is next", async () => {
    renderMine(mine({ self_review: review(), can_edit: false }));
    expect(await screen.findByText("Shipped the leave module on time.")).toBeInTheDocument();
    expect(screen.getByText(/Waiting for your manager/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Submit review" })).toBeNull();
    expect(screen.queryByRole("radio")).toBeNull();
    expect(screen.getByText("Shipped the leave module on time.").closest(".enter")).not.toBeNull(); // the review eases in
  });

  it("shows the released rating, HR's adjustment and the manager's words", async () => {
    renderMine(
      mine({
        cycle: cycle("released"),
        can_edit: false,
        self_review: review(),
        manager_review: review({ kind: "manager", overall: 4, comments: "Steady delivery all year.", reviewer_name: "Mert Kaya" }),
        result: { overall: 4, label: "Exceeds expectations", calibrated: true },
      }),
    );
    expect(await screen.findByText("Your rating: 4 of 5, Exceeds expectations")).toBeInTheDocument();
    expect(screen.getByText("HR adjusted this rating after comparing teams.")).toBeInTheDocument();
    expect(screen.getByText("Steady delivery all year.")).toBeInTheDocument();
    expect(screen.getByText("Shipped the leave module on time.")).toBeInTheDocument();
    expect(screen.queryByText(/appears here after release/)).toBeNull();
    expect(screen.getByText("Your rating: 4 of 5, Exceeds expectations").closest(".enter")).not.toBeNull();
  });

  it("does not claim an adjustment when HR did not change the rating", async () => {
    renderMine(
      mine({
        cycle: cycle("released"),
        can_edit: false,
        self_review: review(),
        manager_review: review({ kind: "manager" }),
        result: { overall: 3, label: "Meets expectations", calibrated: false },
      }),
    );
    expect(await screen.findByText("Your rating: 3 of 5, Meets expectations")).toBeInTheDocument();
    expect(screen.queryByText(/HR adjusted/)).toBeNull();
  });

  it("holds the manager's review back until release, without saying whether it exists", async () => {
    renderMine(mine({ cycle: cycle("calibration"), can_edit: false, self_review: null }));
    expect(await screen.findByText("Your manager's review appears here after release.")).toBeInTheDocument();
    expect(screen.queryByText(/rating:/)).toBeNull();
    expect(screen.getByText("Self reviews are closed")).toBeInTheDocument();
    expect(screen.queryByText(/draft/i)).toBeNull();
  });
});

describe("Review of one person", () => {
  it("shows the manager form when the server allows writing", async () => {
    renderTheirs(theirs({ self_review: review({ comments: "My own words." }) }));
    expect(await screen.findByRole("heading", { name: "Ayla Demir" })).toBeInTheDocument();
    expect(screen.getByText("Software Engineer")).toBeInTheDocument();
    expect(screen.getByText("My own words.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View goals" })).toHaveAttribute("href", "/performance?cycle=7&employee=5");
    expect(screen.getByRole("form", { name: "Manager review" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "Overall rating: 5, Outstanding" }));
    await userEvent.click(screen.getByRole("button", { name: "Submit review" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Submit review" }));
    await waitFor(() => expect(sent("/reviews/7/employees/5", "PUT")).toBeDefined());
    expect(sent("/reviews/7/employees/5", "PUT")?.body).toMatchObject({ overall: 5, submit: true });
  });

  it("says when the person has not submitted a self review", async () => {
    renderTheirs(theirs());
    expect(await screen.findByText("Not submitted yet.")).toBeInTheDocument();
  });

  it("shows a read-only review, with HR's calibration note, when the manager may not write", async () => {
    renderTheirs(
      theirs({
        cycle: cycle("calibration", ["calibrate"]),
        can_write_manager_review: false,
        manager_review: review({ kind: "manager", comments: "Strong quarter.", reviewer_name: "Mert Kaya", calibrated_overall: 3, calibration_note: "Aligned with peers" }),
      }),
    );
    expect(await screen.findByText("Strong quarter.")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Manager review" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
    expect(screen.getByText(/Calibrated to/)).toHaveTextContent("Calibrated to 3: Aligned with peers");
  });

  it("offers calibration only to those the server allows, and checks the note first", async () => {
    renderTheirs(
      theirs({
        cycle: cycle("calibration", ["calibrate"]),
        can_write_manager_review: false,
        can_calibrate: true,
        manager_review: review({ kind: "manager", overall: 4 }),
      }),
    );
    const form = await screen.findByRole("form", { name: "Calibration" });
    const save = within(form).getByRole("button", { name: "Save calibration" });
    expect(within(form).getByRole("radio", { name: "Final rating: 4, Exceeds expectations" })).toBeChecked();
    expect(save).toBeDisabled(); // no note yet
    await userEvent.click(within(form).getByRole("radio", { name: "Final rating: 3, Meets expectations" }));
    const note = within(form).getByLabelText("Reason for the rating");
    await userEvent.type(note, "ab");
    expect(save).toBeDisabled(); // too short
    await userEvent.type(note, "c");
    expect(save).toBeEnabled();
    await userEvent.click(save);
    await waitFor(() => expect(sent("/reviews/7/employees/5/calibrate", "POST")).toBeDefined());
    expect(sent("/reviews/7/employees/5/calibrate", "POST")?.body).toEqual({ overall: 3, note: "abc" });
  });

  it("has no calibration form when the server does not allow it", async () => {
    renderTheirs(theirs({ can_calibrate: false }));
    await screen.findByRole("heading", { name: "Ayla Demir" });
    expect(screen.queryByRole("form", { name: "Calibration" })).toBeNull();
  });

  it("shows the server's refusal inside the form", async () => {
    renderTheirs(theirs({ can_write_manager_review: true }), (url) => {
      if (url.pathname !== `${BASE}/reviews/7/employees/5`) return [];
      return currentMethod() === "PUT" ? failure(403, "You cannot write your own review.") : theirs();
    });
    await userEvent.click(await screen.findByRole("button", { name: "Save draft" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot write your own review.");
  });
});

describe("Review link", () => {
  it("rejects a cycle id that is not a number", async () => {
    renderApp(<Route path="/reviews/:cycleId" element={<ReviewCyclePage />} />, { at: "/reviews/abc", permissions: PERMS, handler: () => [] });
    expect(await screen.findByText("This review link is not valid")).toBeInTheDocument();
  });
});

const row = (over: Partial<TeamReviewRow>): TeamReviewRow => ({
  employee_id: 1,
  employee_name: "Ayla Demir",
  job_title: "Software Engineer",
  goal_progress_pct: 62,
  self_status: "submitted",
  manager_status: "draft",
  can_review: true,
  ...over,
});

describe("Team reviews", () => {
  const withRows = (rows: TeamReviewRow[]) => (url: URL) => {
    if (url.pathname === `${BASE}/cycles`) return [cycle("manager_review", ["manager_review"])];
    if (url.pathname === `${BASE}/reviews/7/team`) return { cycle: cycle("manager_review"), rows };
    return [];
  };
  const renderTeam = (handler: (url: URL) => unknown) =>
    renderApp(<Route path="/" element={<TeamReviewsPage />} />, { permissions: [...PERMS, "performance:review:team"], handler });

  it("lists each person with statuses in words and the right links", async () => {
    renderTeam(
      withRows([
        row({}),
        row({ employee_id: 2, employee_name: "Mert Kaya", job_title: "Designer", goal_progress_pct: null, self_status: "not_submitted", manager_status: "not_started", can_review: false }),
      ]),
    );
    const list = await screen.findByRole("list", { name: "Reviews of your team" });
    expect(screen.getByText("Manager reviews open")).toBeInTheDocument();
    expect(screen.getByText("Managers write their reviews. Goals and check-ins stay open.")).toBeInTheDocument();
    const [first, second] = within(list).getAllByRole("listitem");
    expect(first).toHaveTextContent("Ayla Demir");
    expect(first).toHaveTextContent("Software Engineer");
    expect(first).toHaveTextContent("62%");
    expect(within(first!).getByText("Submitted")).toBeInTheDocument();
    expect(within(first!).getByText("Draft saved")).toBeInTheDocument();
    expect(within(first!).getByRole("link", { name: "Review Ayla Demir" })).toHaveAttribute("href", "/performance/reviews/7?employee=1");
    expect(within(first!).getByRole("link", { name: "Goals of Ayla Demir" })).toHaveAttribute("href", "/performance?cycle=7&employee=1");
    expect(second).toHaveTextContent("No measures yet");
    expect(within(second!).getByText("Not submitted")).toBeInTheDocument();
    expect(within(second!).getByText("Not started")).toBeInTheDocument();
    expect(within(second!).getByRole("link", { name: "Open Mert Kaya" })).toHaveAttribute("href", "/performance/reviews/7?employee=2");
    expect(within(second!).queryByRole("link", { name: /^Review / })).toBeNull();
    expect(list).toHaveClass("enter");
    expect(first).toHaveClass("enter");
  });

  it("says plainly when no one reports to the manager", async () => {
    renderTeam(withRows([]));
    expect(await screen.findByText("No one reports to you")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Reviews of your team" })).toBeNull();
  });

  it("explains a refused request", async () => {
    renderTeam((url) => (url.pathname === `${BASE}/reviews/7/team` ? failure(403, "Only managers can see this.") : withRows([])(url)));
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Reviews of your team" })).toBeNull();
  });

  it("explains a failed load and offers to retry", async () => {
    renderTeam((url) => (url.pathname === `${BASE}/reviews/7/team` ? failure(500, "Database is busy.") : withRows([])(url)));
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
