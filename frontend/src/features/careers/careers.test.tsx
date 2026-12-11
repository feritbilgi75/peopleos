import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ToastProvider } from "@/components/ui/Toast";
import { CareersPage } from "@/features/careers/CareersPage";
import { OpeningsPage } from "@/features/careers/OpeningsPage";
import { PotentialPage } from "@/features/careers/PotentialPage";
import { SuccessionPage } from "@/features/careers/SuccessionPage";
import { failure, renderApp } from "@/test/render";
import type {
  CareerApplication,
  CareerCritical,
  CareerNomination,
  CareerOpening,
  CareerPath,
  CareerPlan,
  CareerReadiness,
  CareerSuggestion,
} from "@/services/talent/career";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/talent/career";
const withToasts = (el: React.ReactNode) => <ToastProvider>{el}</ToastProvider>;

/** The JSON bodies the page sent to `path` with `method`, in order. */
function sent(path: string, method = "POST") {
  const calls = vi.mocked(fetch as unknown as (u: URL | string, i?: RequestInit) => Promise<Response>).mock.calls;
  return calls
    .filter(([u, init]) => new URL(String(u), "http://localhost").pathname === path && init?.method === method)
    .map(([, init]) => JSON.parse(String(init?.body ?? "null")) as unknown);
}

const path = (over: Partial<CareerPath> = {}): CareerPath => ({
  key: "eng-track",
  name: "Engineering craft",
  description: "From features to direction.",
  active: true,
  steps: [
    { id: 1, position: 1, title: "Engineer", summary: "Delivers features.", skills: [{ skill_key: "python", skill_name: "Python", required_level: 3, weight: 3 }] },
    {
      id: 2,
      position: 2,
      title: "Senior Engineer",
      summary: "",
      skills: [
        { skill_key: "python", skill_name: "Python", required_level: 4, weight: 3 },
        { skill_key: "sql", skill_name: "SQL", required_level: 3, weight: 2 },
      ],
    },
  ],
  ...over,
});

const readiness = (target: number | null = 2): CareerReadiness => ({
  target_step_id: target,
  steps: [
    { step_id: 1, path_key: "eng-track", path_name: "Engineering craft", position: 1, title: "Engineer", readiness_pct: 100, skills_met: 1, skills_total: 1, missing: [], is_target: target === 1 },
    {
      step_id: 2,
      path_key: "eng-track",
      path_name: "Engineering craft",
      position: 2,
      title: "Senior Engineer",
      readiness_pct: 60,
      skills_met: 1,
      skills_total: 2,
      missing: [{ skill_key: "sql", skill_name: "SQL", required: 3, current: 2, weight: 2 }],
      is_target: target === 2,
    },
  ],
});

describe("Careers page", () => {
  it("shows the target step with its readiness number and the missing skills", async () => {
    renderApp(<Route path="/" element={withToasts(<CareersPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => (url.pathname === `${BASE}/paths` ? [path()] : url.pathname === `${BASE}/me/readiness` ? readiness() : null),
    });
    const target = await screen.findByRole("region", { name: "Your target step" });
    expect(within(target).getByText("Senior Engineer")).toBeInTheDocument();
    expect(within(target).getByText("60%")).toBeInTheDocument();
    expect(within(target).getByText(/1 of 2 required skills met/)).toBeInTheDocument();
    expect(within(target).getByText(/SQL \(you are at 2, needs 3\)/)).toBeInTheDocument();
    expect(within(target).getByRole("meter", { name: "Readiness for Senior Engineer" })).toHaveAttribute("aria-valuenow", "60");
    expect(screen.getByText("Your target", { selector: "span" })).toBeInTheDocument(); // pill with text on the step
    expect(screen.queryByRole("tab", { name: "Manage paths" })).toBeNull(); // not HR
    expect(screen.queryByRole("link", { name: "Succession" })).toBeNull();
  });

  it("says 'no current level' for a skill with no level on record, and which levels count", async () => {
    const r = readiness();
    r.steps[1]!.missing = [{ skill_key: "python", skill_name: "Python", required: 3, current: 0, weight: 3 }];
    renderApp(<Route path="/" element={withToasts(<CareersPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => (url.pathname === `${BASE}/paths` ? [path()] : url.pathname === `${BASE}/me/readiness` ? r : null),
    });
    const target = await screen.findByRole("region", { name: "Your target step" });
    expect(within(target).getByText(/Python \(no current level, needs 3\)/)).toBeInTheDocument();
    expect(within(target).queryByText(/you are at 0/)).toBeNull();
    expect(screen.getByText(/Your own rating is shown there beside them but does not count until it is confirmed/)).toBeInTheDocument();
  });

  it("sets a step as the target and tells the person what happens next", async () => {
    renderApp(<Route path="/" element={withToasts(<CareersPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => {
        if (url.pathname === `${BASE}/paths`) return [path()];
        if (url.pathname === `${BASE}/me/readiness`) return readiness(null);
        if (url.pathname === `${BASE}/me/target`) return { target: { step_id: 1, step_title: "Engineer", path_key: "eng-track", path_name: "Engineering craft", set_at: "2026-11-24T10:00:00Z" } };
        return null;
      },
    });
    expect(await screen.findByText("You have not chosen a target step yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Set as my target: Engineer" }));
    await waitFor(() => expect(sent(`${BASE}/me/target`, "PUT")).toEqual([{ step_id: 1 }]));
    expect(await screen.findByText("Target step saved")).toBeInTheDocument();
  });

  it("says so when there are no paths, and explains a failed load", async () => {
    renderApp(<Route path="/" element={withToasts(<CareersPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => (url.pathname === `${BASE}/paths` ? [] : readiness()),
    });
    expect(await screen.findByText("No career paths yet")).toBeInTheDocument();
    cleanup();
    renderApp(<Route path="/" element={withToasts(<CareersPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => (url.pathname === `${BASE}/paths` ? failure(500, "Database is busy.") : readiness()),
    });
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("lets HR create a path: it checks the form first, then sends the steps in order", async () => {
    renderApp(<Route path="/" element={withToasts(<CareersPage />)} />, {
      permissions: ["career:use", "career:manage", "career:team"],
      handler: (url) => {
        if (url.pathname === `${BASE}/paths`) return [];
        if (url.pathname === "/api/v1/talent/learning/skills") return [{ key: "python", name: "Python", category: "Engineering" }];
        return path();
      },
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Manage paths" }));
    await userEvent.click(await screen.findByRole("button", { name: "New path" }));
    const form = screen.getByRole("dialog");
    await userEvent.type(within(form).getByLabelText("Key"), "eng-track");
    await userEvent.click(within(form).getByRole("button", { name: "Create path" }));
    expect(await within(form).findByText("Give the path a name.")).toBeInTheDocument();
    expect(sent(`${BASE}/paths`)).toEqual([]); // nothing was sent yet
    await userEvent.type(within(form).getByLabelText("Name"), "Engineering craft");
    await userEvent.type(within(form).getByLabelText("Step 1 title"), "Engineer");
    await userEvent.click(within(form).getByRole("button", { name: "Add a skill" }));
    await userEvent.selectOptions(within(form).getByLabelText("Step 1 skill 1"), "python");
    await userEvent.click(within(form).getByRole("button", { name: "Add a step" }));
    await userEvent.type(within(form).getByLabelText("Step 2 title"), "Senior Engineer");
    await userEvent.click(within(form).getByRole("button", { name: "Create path" }));
    await waitFor(() => expect(sent(`${BASE}/paths`)).toHaveLength(1));
    expect(sent(`${BASE}/paths`)[0]).toMatchObject({
      key: "eng-track",
      name: "Engineering craft",
      active: true,
      steps: [
        { id: null, title: "Engineer", skills: [{ skill_key: "python", required_level: 3, weight: 2 }] },
        { id: null, title: "Senior Engineer", skills: [] },
      ],
    });
  });
});

const opening = (over: Partial<CareerOpening> = {}): CareerOpening => ({
  id: 7,
  title: "Senior Engineer",
  department_id: 1,
  department_name: "Engineering",
  hiring_manager_name: "Deniz Arslan",
  headcount: 1,
  opened_at: "2026-11-10T09:00:00Z",
  skills: [
    { skill_key: "python", skill_name: "Python", min_level: 4, my_level: 4, met: true, required: true },
    { skill_key: "cloud", skill_name: "Cloud", min_level: 3, my_level: null, met: false, required: false },
  ],
  skills_met: 1,
  skills_total: 2,
  my_application_stage: null,
  can_apply: true,
  blocked_reason: null,
  ...over,
});

const application = (over: Partial<CareerApplication> = {}): CareerApplication => ({
  id: 3,
  requisition_id: 7,
  title: "Senior Engineer",
  department_name: "Engineering",
  stage: "interview",
  stage_text: "interview",
  applied_at: "2026-11-12T09:00:00Z",
  updated_at: "2026-11-20T09:00:00Z",
  ...over,
});

describe("Internal openings", () => {
  it("shows the skill fit and applies with a note", async () => {
    const { requested } = renderApp(<Route path="/" element={withToasts(<OpeningsPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => {
        if (url.pathname === `${BASE}/openings`) return [opening(), opening({ id: 8, title: "Team Lead", skills: [], skills_met: 0, skills_total: 0, can_apply: false, blocked_reason: "You are the hiring manager for this opening." })];
        if (url.pathname === `${BASE}/openings/7/apply`) return application();
        return [];
      },
    });
    expect(await screen.findByText("1 of 2 skills met")).toBeInTheDocument();
    expect(screen.getByText(/Cloud none of 3/)).toBeInTheDocument();
    expect(screen.getByText("You are the hiring manager for this opening.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Apply for Team Lead" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Apply for Senior Engineer" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/Your own manager is told only when your application reaches the interview stage/)).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText(/A short note/), "I would like to move.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send application" }));
    await waitFor(() => expect(sent(`${BASE}/openings/7/apply`)).toEqual([{ note: "I would like to move." }]));
    const call = vi.mocked(fetch as unknown as (u: URL | string, i?: RequestInit) => Promise<Response>).mock.calls.find(([u]) => String(u).includes("/apply"));
    expect((call?.[1]?.headers as Record<string, string>)["Idempotency-Key"]).toMatch(/^career-/);
    expect(requested.some((u) => u.pathname === `${BASE}/openings`)).toBe(true);
    expect(await screen.findByText("Application sent")).toBeInTheDocument();
  });

  it("shows my applications with the stage as text and handles an empty list", async () => {
    renderApp(<Route path="/" element={withToasts(<OpeningsPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => (url.pathname === `${BASE}/openings` ? [] : url.pathname === `${BASE}/me/applications` ? [application(), application({ id: 4, requisition_id: 9, title: "Analyst", stage: "rejected" })] : null),
    });
    expect(await screen.findByText("No internal openings right now")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /My applications/ }));
    expect(await screen.findByText("Interview")).toBeInTheDocument();
    expect(screen.getByText("Closed without an offer")).toBeInTheDocument();
    cleanup();
    renderApp(<Route path="/" element={withToasts(<OpeningsPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => (url.pathname === `${BASE}/me/applications` ? [] : []),
    });
    await userEvent.click(await screen.findByRole("tab", { name: /My applications/ }));
    expect(await screen.findByText("You have not applied for anything yet")).toBeInTheDocument();
  });

  it("explains a refusal from the server inside the dialog", async () => {
    renderApp(<Route path="/" element={withToasts(<OpeningsPage />)} />, {
      permissions: ["career:use"],
      handler: (url) => (url.pathname === `${BASE}/openings` ? [opening()] : url.pathname.endsWith("/apply") ? failure(409, "You already applied for this opening.") : []),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Apply for Senior Engineer" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Send application" }));
    expect(await within(screen.getByRole("dialog")).findByText("You already applied for this opening.")).toBeInTheDocument();
  });

  it("lets HR apply a due internal hire to the employee record after a confirmation", async () => {
    const move = (over: Record<string, unknown> = {}) => ({
      application_id: 12,
      employee_id: 5,
      employee_name: "Ayla Demir",
      from_job_title: "Engineer",
      to_job_title: "Senior Engineer",
      to_department_name: "Engineering",
      effective_date: "2026-11-24",
      kind: "promotion",
      status: "due",
      applied_at: null,
      change_types: [],
      can_apply: true,
      ...over,
    });
    const { requested } = renderApp(<Route path="/" element={withToasts(<OpeningsPage />)} />, {
      permissions: ["career:use", "career:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/internal/moves`) return [move(), move({ application_id: 13, employee_name: "Can Ersoy", status: "waiting", can_apply: false })];
        if (url.pathname === `${BASE}/internal/moves/12/apply`) return move({ status: "applied", can_apply: false, change_types: ["promotion", "transfer"] });
        return [];
      },
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Internal hires" }));
    expect(await screen.findByText("Ready to apply")).toBeInTheDocument();
    expect(screen.getByText("Starts later")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Apply the move of Can Ersoy" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Apply the move of Ayla Demir" }));
    const confirm = await screen.findByRole("dialog", { name: "Apply this move to the employee record?" });
    expect(within(confirm).getByText(/cannot be applied a second time/)).toBeInTheDocument();
    await userEvent.click(within(confirm).getByRole("button", { name: "Apply to record" }));
    expect(await screen.findByText("Employee record updated")).toBeInTheDocument();
    expect(requested.filter((u) => u.pathname === `${BASE}/internal/moves/12/apply`)).toHaveLength(1);
  });

  it("does not show internal hires without career:manage", async () => {
    renderApp(<Route path="/" element={withToasts(<OpeningsPage />)} />, { permissions: ["career:use"], handler: () => [] });
    await screen.findByRole("tab", { name: /My applications/ });
    expect(screen.queryByRole("tab", { name: "Internal hires" })).toBeNull();
  });
});

const suggestion = (over: Partial<CareerSuggestion> = {}): CareerSuggestion => ({
  employee_id: 11,
  name: "Ayla Demir",
  job_title: "Software Engineer",
  department_name: "Engineering",
  met_count: 2,
  suggested: true,
  nomination_status: null,
  criteria: [
    { key: "rating", label: "Performance rating", rule: "Latest released rating is 4 or higher", met: true, has_data: true, value: "4 of 5", detail: "Latest released rating is 4 of 5, which meets the bar of 4." },
    { key: "goals", label: "Goal progress", rule: "Goal progress is 80% or higher", met: true, has_data: true, value: "82%", detail: "Goal progress is 82%, which meets the bar of 80%." },
    { key: "growth", label: "Readiness or learning", rule: "x", met: false, has_data: false, value: "No data", detail: "No target step is set and no course was passed in the last 12 months." },
  ],
  ...over,
});

const nomination = (over: Partial<CareerNomination> = {}): CareerNomination => ({
  id: 5,
  employee_id: 11,
  employee_name: "Ayla Demir",
  job_title: "Software Engineer",
  status: "nominated",
  reason: "Leads hard releases and teaches others.",
  nominated_by_name: "Mert Kaya",
  created_at: "2026-11-20T09:00:00Z",
  decided_by_name: null,
  decided_at: null,
  decision_note: null,
  met_count: 2,
  criteria: suggestion().criteria,
  can_decide: true,
  can_withdraw: true,
  ...over,
});

describe("High potential", () => {
  it("lists the three criteria per person with a text status, then nominates with a reason", async () => {
    renderApp(<Route path="/" element={withToasts(<PotentialPage />)} />, {
      permissions: ["career:use", "career:team"],
      handler: (url) => {
        if (url.pathname === `${BASE}/potential/suggestions`) return { items: [suggestion()], total: 1, advice: "Suggestions are advice.", rule_version: "potential-1" };
        if (url.pathname === `${BASE}/potential/nominations`) return nomination();
        return null;
      },
    });
    expect(await screen.findByText("Ayla Demir")).toBeInTheDocument();
    expect(screen.getByText("2 of 3 criteria met")).toBeInTheDocument();
    expect(screen.getAllByText("Met")).toHaveLength(2);
    expect(screen.getByText("No data")).toBeInTheDocument(); // a missing fact says so, not "not met"
    expect(screen.getByText(/meets the bar of 80%/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Nominate someone else" })).toBeNull(); // HR only
    await userEvent.click(screen.getByRole("button", { name: "Nominate Ayla Demir" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Reason"), "too short");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send nomination" }));
    expect(await within(dialog).findByText("Write a reason of at least 10 characters.")).toBeInTheDocument();
    expect(sent(`${BASE}/potential/nominations`)).toEqual([]);
    await userEvent.type(within(dialog).getByLabelText("Reason"), " and more words");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send nomination" }));
    await waitFor(() => expect(sent(`${BASE}/potential/nominations`)).toEqual([{ employee_id: 11, reason: "too short and more words" }]));
    expect(await screen.findByText("Nomination sent to HR")).toBeInTheDocument();
  });

  it("shows a waiting nomination as a pill instead of a button and says when nobody qualifies", async () => {
    renderApp(<Route path="/" element={withToasts(<PotentialPage />)} />, {
      permissions: ["career:use", "career:team"],
      handler: (url) => (url.pathname === `${BASE}/potential/suggestions` ? { items: [suggestion({ nomination_status: "nominated" })], total: 1, advice: "a", rule_version: "x" } : null),
    });
    expect(await screen.findByText("Waiting for HR")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Nominate Ayla Demir" })).toBeNull();
    cleanup();
    renderApp(<Route path="/" element={withToasts(<PotentialPage />)} />, {
      permissions: ["career:use", "career:team"],
      handler: (url) => (url.pathname === `${BASE}/potential/suggestions` ? { items: [], total: 0, advice: "a", rule_version: "x" } : null),
    });
    expect(await screen.findByText("No suggestions right now")).toBeInTheDocument();
  });

  it("asks the server for everyone when the box is ticked", async () => {
    const { requested } = renderApp(<Route path="/" element={withToasts(<PotentialPage />)} />, {
      permissions: ["career:use", "career:team"],
      handler: () => ({ items: [], total: 0, advice: "a", rule_version: "x" }),
    });
    await userEvent.click(await screen.findByLabelText(/Also show people who meet fewer than two criteria/));
    await waitFor(() => expect(requested.some((u) => u.searchParams.get("only_suggested") === "false")).toBe(true));
  });

  it("lets HR confirm a nomination only with a written reason", async () => {
    renderApp(<Route path="/" element={withToasts(<PotentialPage />)} />, {
      permissions: ["career:use", "career:team", "career:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/potential/suggestions`) return { items: [], total: 0, advice: "a", rule_version: "x" };
        if (url.pathname === `${BASE}/potential/nominations`) return [nomination(), nomination({ id: 6, employee_id: 12, employee_name: "Can Aksoy", can_decide: false, status: "confirmed", decided_by_name: "Deniz Arslan", decided_at: "2026-11-22T09:00:00Z" })];
        if (url.pathname === `${BASE}/potential/nominations/5/decide`) return nomination({ status: "confirmed" });
        return null;
      },
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Nominations" }));
    expect(await screen.findByRole("button", { name: "Confirm Ayla Demir" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm Can Aksoy" })).toBeNull(); // not allowed: no button
    expect(screen.getByText("Confirmed by HR")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm Ayla Demir" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/The rule only advises/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Confirm high potential" }));
    expect(await within(dialog).findByText("Write a reason of at least 10 characters.")).toBeInTheDocument();
    expect(sent(`${BASE}/potential/nominations/5/decide`)).toEqual([]);
    await userEvent.type(within(dialog).getByLabelText("Reason for your decision"), "Read the reasons with the line manager.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Confirm high potential" }));
    await waitFor(() => expect(sent(`${BASE}/potential/nominations/5/decide`)).toEqual([{ decision: "confirmed", note: "Read the reasons with the line manager." }]));
  });

  it("withdraws a nomination after a confirmation question", async () => {
    renderApp(<Route path="/" element={withToasts(<PotentialPage />)} />, {
      permissions: ["career:use", "career:team"],
      handler: (url) => {
        if (url.pathname === `${BASE}/potential/suggestions`) return { items: [], total: 0, advice: "a", rule_version: "x" };
        if (url.pathname === `${BASE}/potential/nominations`) return [nomination({ can_decide: false })];
        return nomination({ status: "withdrawn" });
      },
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Nominations" }));
    expect(screen.queryByRole("button", { name: "Confirm Ayla Demir" })).toBeNull();
    await userEvent.click(await screen.findByRole("button", { name: "Withdraw nomination of Ayla Demir" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(sent(`${BASE}/potential/nominations/5/withdraw`)).toHaveLength(1));
  });

  it("explains a forbidden load", async () => {
    renderApp(<Route path="/" element={withToasts(<PotentialPage />)} />, {
      permissions: ["career:use", "career:team"],
      handler: () => failure(403, "You do not have access to this resource."),
    });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});

const critical = (over: Partial<CareerCritical> = {}): CareerCritical => ({
  position_id: 4,
  code: "ENG-01",
  title: "Head of Engineering",
  department_id: 1,
  department_name: "Engineering",
  reason: "Hard to refill.",
  marked_at: "2026-10-01T09:00:00Z",
  plan_id: 9,
  incumbent_name: "Mert Kaya",
  risk_of_loss: "high",
  successors_total: 2,
  successors_ready_now: 0,
  warnings: [{ code: "no_ready_successor", text: "No successor is ready now" }],
  ...over,
});

const plan = (over: Partial<CareerPlan> = {}): CareerPlan => ({
  id: 9,
  position_id: 4,
  position_title: "Head of Engineering",
  department_name: "Engineering",
  incumbent_employee_id: 3,
  incumbent_name: "Mert Kaya",
  target_step_id: 2,
  target_step_title: "Manager",
  risk_of_loss: "high",
  updated_at: "2026-11-20T09:00:00Z",
  warnings: [],
  successors: [
    { employee_id: 21, name: "Ece Yildiz", job_title: "Senior Engineer", rank: 1, readiness: "one_to_two_years", readiness_text: "In 1 to 2 years", readiness_pct: 66.7, suggested_readiness: "one_to_two_years", note: "" },
    { employee_id: 22, name: "Kerem Acar", job_title: "Engineer", rank: 2, readiness: "later", readiness_text: "In 3 or more years", readiness_pct: 20, suggested_readiness: "later", note: "" },
  ],
  ...over,
});

describe("Succession", () => {
  const overview = (items: CareerCritical[]) => ({
    items,
    pool: { critical_total: items.length, with_plan: items.filter((i) => i.plan_id !== null).length, with_ready_successor: 0, without_ready_successor: items.length },
  });

  it("describes the pool in a sentence and names every warning in words", async () => {
    renderApp(<Route path="/" element={withToasts(<SuccessionPage />)} />, {
      permissions: ["career:use", "career:team", "career:manage"],
      handler: (url) =>
        url.pathname === `${BASE}/succession/critical`
          ? overview([critical(), critical({ position_id: 5, title: "Team Lead, Operations", plan_id: null, incumbent_name: null, risk_of_loss: null, successors_total: 0, warnings: [{ code: "no_plan", text: "No succession plan yet" }] })])
          : null,
    });
    expect(await screen.findByText(/critical positions\./)).toBeInTheDocument();
    expect(screen.getByText("No successor is ready now")).toBeInTheDocument();
    expect(screen.getByText("No succession plan yet")).toBeInTheDocument();
    expect(screen.getByText("High risk of loss")).toBeInTheDocument();
    expect(screen.getByText("0 of 2 ready now")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open plan for Head of Engineering" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create plan for Team Lead, Operations" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Paths and my target" })).toBeInTheDocument();
  });

  it("opens a plan, shows ranked successors with their scores and saves a changed risk", async () => {
    renderApp(<Route path="/" element={withToasts(<SuccessionPage />)} />, {
      permissions: ["career:use", "career:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/succession/critical`) return overview([critical()]);
        if (url.pathname === `${BASE}/succession/plans/9`) return plan();
        if (url.pathname === `${BASE}/paths`) return [path()];
        if (url.pathname === "/api/v1/directory/employees") return { items: [], total: 0, limit: 30, offset: 0 };
        return null;
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Open plan for Head of Engineering" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Only HR sees this/)).toBeInTheDocument();
    expect(await within(dialog).findByText(/Score 67% for the step\. It suggests: In 1 to 2 years\./)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Remove Ece Yildiz, Senior Engineer" })).toBeInTheDocument();
    await userEvent.selectOptions(within(dialog).getByLabelText("Risk of losing the incumbent"), "low");
    await userEvent.click(within(dialog).getByRole("button", { name: "Move Kerem Acar, Engineer up" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save plan" }));
    await waitFor(() => expect(sent(`${BASE}/succession/plans/9`, "PUT")).toEqual([{ incumbent_employee_id: 3, target_step_id: 2, risk_of_loss: "low" }]));
    await waitFor(() =>
      expect(sent(`${BASE}/succession/plans/9/successors`, "PUT")).toEqual([
        { successors: [{ employee_id: 22, readiness: "later", note: "" }, { employee_id: 21, readiness: "one_to_two_years", note: "" }] },
      ]),
    );
  });

  it("starts with an empty state and marks a position as critical with a reason", async () => {
    renderApp(<Route path="/" element={withToasts(<SuccessionPage />)} />, {
      permissions: ["career:use", "career:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/succession/critical`) return overview([]);
        if (url.pathname === `${BASE}/succession/positions`) return [{ position_id: 4, code: "ENG-01", title: "Head of Engineering", department_id: 1, department_name: "Engineering", status: "active", critical: false }];
        if (url.pathname === `${BASE}/succession/critical/4`) return critical();
        return null;
      },
    });
    expect(await screen.findByText("No critical positions yet")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Mark a position as critical" })[0]!);
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark as critical" }));
    expect(await within(dialog).findByText("Choose a position.")).toBeInTheDocument();
    await userEvent.selectOptions(within(dialog).getByLabelText("Position"), "4");
    await userEvent.type(within(dialog).getByLabelText("Why is it critical?"), "Hard to refill quickly.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark as critical" }));
    await waitFor(() => expect(sent(`${BASE}/succession/critical/4`, "PUT")).toEqual([{ reason: "Hard to refill quickly." }]));
  });

  it("shows a refusal from the server instead of failing silently", async () => {
    renderApp(<Route path="/" element={withToasts(<SuccessionPage />)} />, {
      permissions: ["career:use", "career:manage"],
      handler: () => failure(403, "You do not have access to this resource."),
    });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});
