import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ToastProvider } from "@/components/ui/Toast";
import { CertificationsPage } from "@/features/learning/CertificationsPage";
import { CoursesAdminPage } from "@/features/learning/CoursesAdminPage";
import { LearningPage } from "@/features/learning/LearningPage";
import { MyLearningPage } from "@/features/learning/MyLearningPage";
import { TeamLearningPage } from "@/features/learning/TeamLearningPage";
import { failure, renderApp } from "@/test/render";
import type { Certification, Course, Gaps, Program, Recommendations, Team } from "@/services/talent/learning";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/talent/learning";

const course = (over: Partial<Course> = {}): Course => ({
  key: "py-201",
  title: "Python for production services",
  skill_key: "python",
  skill_name: "Python",
  target_level: 3,
  hours: 16,
  active: true,
  provider: "Corvane Academy",
  delivery: "online",
  capacity: null,
  enrolled_count: 0,
  seats_left: null,
  my_status: null,
  ...over,
});

const cert = (over: Partial<Certification> = {}): Certification => ({
  id: 1,
  employee_id: 5,
  employee_name: "Test User",
  type_key: "first-aid",
  type_name: "Workplace first aid",
  skill_name: null,
  issued_on: "2025-01-10",
  expires_on: "2026-12-19",
  status: "expiring",
  status_text: "Expiring in 25 days",
  days_left: 25,
  evidence_ref: null,
  ...over,
});

/** The JSON bodies the page sent, in order, for requests to `path`. */
function sent(path: string) {
  const calls = vi.mocked(fetch as unknown as (u: URL | string, i?: RequestInit) => Promise<Response>).mock.calls;
  return calls
    .filter(([u, init]) => new URL(String(u), "http://localhost").pathname === path && init?.method === "POST")
    .map(([, init]) => JSON.parse(String(init?.body ?? "null")) as unknown);
}

const withToasts = (el: React.ReactNode) => <ToastProvider>{el}</ToastProvider>;

describe("Catalogue", () => {
  it("lists courses with their seats and enrols from a row", async () => {
    const courses = [
      course(),
      course({ key: "sec-201", title: "Secure coding", skill_name: "Security", capacity: 10, seats_left: 3 }),
      course({ key: "cloud-201", title: "Cloud foundations", skill_name: "Cloud", capacity: 5, seats_left: 0 }),
      course({ key: "ts-201", title: "TypeScript in practice", my_status: "enrolled" }),
    ];
    renderApp(<Route path="/" element={withToasts(<LearningPage />)} />, {
      permissions: ["learning:use"],
      handler: (url) => {
        if (url.pathname === `${BASE}/courses`) return courses;
        if (url.pathname === `${BASE}/skills`) return [{ key: "python", name: "Python", category: "Engineering" }];
        if (url.pathname === `${BASE}/enrolments`) return { items: [{ course_title: "Python for production services" }] };
        return [];
      },
    });
    expect(await screen.findByText("Secure coding")).toBeInTheDocument();
    expect(screen.getByText("3 of 10 seats left")).toBeInTheDocument();
    expect(screen.getByText("Full")).toBeInTheDocument(); // text on the pill, not colour alone
    expect(screen.getByRole("button", { name: "Enrol in Cloud foundations" })).toBeDisabled();
    expect(screen.getByText("Enrolled", { selector: "span" })).toBeInTheDocument(); // already following one
    expect(screen.queryByRole("button", { name: "Enrol in TypeScript in practice" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Enrol in Python for production services" }));
    await waitFor(() => expect(sent(`${BASE}/enrolments`)).toEqual([{ course_key: "py-201" }]));
  });

  it("sends the search to the server and says so when nothing matches", async () => {
    const { requested } = renderApp(<Route path="/" element={withToasts(<LearningPage />)} />, {
      permissions: ["learning:use"],
      handler: (url) => (url.pathname === `${BASE}/courses` && url.searchParams.get("q") ? [] : url.pathname === `${BASE}/courses` ? [course()] : []),
    });
    await screen.findByText("Python for production services");
    await userEvent.type(screen.getByLabelText("Search courses"), "zzz");
    expect(await screen.findByText(/No course matches/)).toBeInTheDocument();
    expect(requested.some((u) => u.searchParams.get("q") === "zzz")).toBe(true);
  });

  it("explains a failed load and offers to retry", async () => {
    renderApp(<Route path="/" element={withToasts(<LearningPage />)} />, {
      permissions: ["learning:use"],
      handler: (url) => (url.pathname === `${BASE}/courses` ? failure(500, "Database is busy.") : []),
    });
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows programs with their courses and enrols in all of them", async () => {
    const program: Program = {
      key: "eng-foundations",
      title: "Engineering foundations",
      description: "Core practice for engineers.",
      active: true,
      courses: [{ key: "py-201", title: "Python for production services", hours: 16 }, { key: "test-201", title: "Testing strategies", hours: 10 }],
      total_hours: 26,
    };
    renderApp(<Route path="/" element={withToasts(<LearningPage />)} />, {
      permissions: ["learning:use"],
      handler: (url) => {
        if (url.pathname === `${BASE}/programs`) return [program];
        if (url.pathname === `${BASE}/enrolments`) return { items: [] };
        return [];
      },
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Programs" }));
    expect(await screen.findByText("Engineering foundations")).toBeInTheDocument();
    expect(screen.getByText(/2 courses, 26 hours in total/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Enrol in program Engineering foundations" }));
    await waitFor(() => expect(sent(`${BASE}/enrolments`)).toEqual([{ program_key: "eng-foundations" }]));
  });

  it("shows my enrolments with text status and asks before leaving a course", async () => {
    const rows = [
      { id: 1, employee_id: 5, course_key: "py-201", course_title: "Python for production services", skill_name: "Python", hours: 16, program_key: null, status: "enrolled", outcome: null, enrolled_at: "2026-11-01T09:00:00Z", completed_at: null },
      { id: 2, employee_id: 5, course_key: "sec-201", course_title: "Secure coding", skill_name: "Security", hours: 8, program_key: null, status: "completed", outcome: "pass", enrolled_at: "2026-09-01T09:00:00Z", completed_at: "2026-09-20T09:00:00Z" },
    ];
    renderApp(<Route path="/" element={withToasts(<LearningPage />)} />, {
      permissions: ["learning:use"],
      handler: (url) => (url.pathname === `${BASE}/enrolments` ? rows : []),
    });
    await userEvent.click(await screen.findByRole("tab", { name: "My enrolments" }));
    expect(await screen.findByText("Passed")).toBeInTheDocument();
    expect(screen.getByText("Enrolled", { selector: "span" })).toBeInTheDocument();
    expect(screen.getByText(/20 Sept? 2026/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Leave Python for production services" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/You will no longer be enrolled/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Leave course" }));
    await waitFor(() => expect(sent(`${BASE}/enrolments/1/withdraw`)).toHaveLength(1));
  });

  it("invites the learner to browse when they have no enrolments", async () => {
    renderApp(<Route path="/" element={withToasts(<LearningPage />)} />, {
      permissions: ["learning:use"],
      handler: () => [],
    });
    await userEvent.click(await screen.findByRole("tab", { name: "My enrolments" }));
    expect(await screen.findByText("You are not enrolled in anything yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Browse the catalogue" }));
    expect(screen.getByRole("tab", { name: "Catalogue", selected: true })).toBeInTheDocument();
  });

  it("shows the admin link only to people who manage the catalogue", async () => {
    renderApp(<Route path="/" element={withToasts(<LearningPage />)} />, {
      permissions: ["learning:use"],
      handler: () => [],
    });
    await screen.findByRole("tab", { name: "Catalogue" });
    expect(screen.queryByText("Manage courses")).toBeNull();
    cleanup();
    renderApp(<Route path="/" element={withToasts(<LearningPage />)} />, {
      permissions: ["learning:use", "learning:manage"],
      handler: () => [],
    });
    expect(await screen.findByText("Manage courses")).toBeInTheDocument();
  });
});

describe("My learning", () => {
  const skillRows = [
    { skill_key: "python", name: "Python", category: "Engineering", current_level: 3, current_source: "manager", assessed_at: "2026-10-01T09:00:00Z", self_level: 5, self_assessed_at: "2026-10-02T09:00:00Z" },
    { skill_key: "sql", name: "SQL and data modelling", category: "Engineering", current_level: 2, current_source: "seed", assessed_at: null, self_level: null, self_assessed_at: null },
  ];
  const gaps = (over: Partial<Gaps> = {}): Gaps => ({
    needs_target: false,
    step: { id: 7, path_name: "Analytics track", title: "Senior analyst", position: 2, skills: 2 },
    items: [
      { skill_key: "data_analysis", skill_name: "Data analysis", required: 4, current: 2, gap: 2, weight: 3 },
      { skill_key: "python", skill_name: "Python", required: 3, current: 3, gap: 0, weight: 1 },
    ],
    skills_met: 1,
    skills_total: 2,
    ...over,
  });
  const recs = (over: Partial<Recommendations> = {}): Recommendations => ({
    needs_target: false,
    step: gaps().step,
    items: [
      { kind: "course", skill_key: "data_analysis", course_key: "data-201", certification_id: null, title: "Analytics with SQL and notebooks", hours: 14, reason: "Data analysis: you are at level 2, Senior analyst needs 4. This course targets level 4 (14 h)." },
      { kind: "renewal", skill_key: null, course_key: null, certification_id: 3, title: "Renew Workplace first aid", hours: null, reason: "Workplace first aid expires in 25 days. Renew it to keep the certification valid." },
    ],
    advice: "Suggestions are advice. Enrolling is your decision.",
    ...over,
  });
  const handler = (g: Gaps, r: Recommendations) => (url: URL) => {
    if (url.pathname === `${BASE}/employees/5/skills`) return skillRows;
    if (url.pathname === `${BASE}/employees/5/gaps`) return g;
    if (url.pathname === `${BASE}/employees/5/recommendations`) return r;
    if (url.pathname === `${BASE}/steps`) return [{ id: 7, path_name: "Analytics track", title: "Senior analyst", position: 2, skills: 2 }];
    if (url.pathname === `${BASE}/skills`) return [{ key: "python", name: "Python", category: "Engineering" }, { key: "sql", name: "SQL and data modelling", category: "Engineering" }];
    if (url.pathname === `${BASE}/enrolments`) return { items: [{ course_title: "Analytics with SQL and notebooks" }] };
    return [];
  };

  it("shows the current level and the own rating side by side, with numbers", async () => {
    renderApp(<Route path="/" element={withToasts(<MyLearningPage />)} />, { permissions: ["learning:use"], handler: handler(gaps(), recs()) });
    expect(await screen.findByText("SQL and data modelling")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Current level 3 of 5" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Your own rating 5 of 5" })).toBeInTheDocument();
    expect(screen.getByText("Not rated")).toBeInTheDocument();
    expect(screen.getByText(/Set by your manager/)).toBeInTheDocument();
  });

  it("shows gaps with the level numbers, and suggestions with their reason", async () => {
    renderApp(<Route path="/" element={withToasts(<MyLearningPage />)} />, { permissions: ["learning:use"], handler: handler(gaps(), recs()) });
    expect(await screen.findByText(/1 of 2 skills for/)).toBeInTheDocument();
    expect(screen.getByText("2 levels short")).toBeInTheDocument();
    expect(screen.getByText("Met")).toBeInTheDocument();
    expect(screen.getByText(/You are at level 2. This step needs level 4./)).toBeInTheDocument();
    expect(await screen.findByText(/Data analysis: you are at level 2, Senior analyst needs 4/)).toBeInTheDocument();
    expect(screen.getByText("Suggestions are advice. Enrolling is your decision.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View certification" })).toHaveAttribute("href", "/learning/certifications");
    await userEvent.click(screen.getByRole("button", { name: "Enrol in Analytics with SQL and notebooks" }));
    await waitFor(() => expect(sent(`${BASE}/enrolments`)).toEqual([{ course_key: "data-201" }]));
  });

  it("asks for a career step instead of guessing one", async () => {
    renderApp(<Route path="/" element={withToasts(<MyLearningPage />)} />, {
      permissions: ["learning:use"],
      handler: handler(gaps({ needs_target: true, step: null, items: [], skills_met: 0, skills_total: 0 }), recs({ needs_target: true, step: null, items: [] })),
    });
    expect(await screen.findByText("Choose a career step to see your gaps")).toBeInTheDocument();
    expect(screen.queryByText("Suggestions")).toBeNull(); // no step, so no suggestions
  });

  it("asks the server for the gaps of the step the learner picks", async () => {
    const { requested } = renderApp(<Route path="/" element={withToasts(<MyLearningPage />)} />, {
      permissions: ["learning:use"],
      handler: handler(gaps({ needs_target: true, step: null, items: [], skills_met: 0, skills_total: 0 }), recs()),
    });
    await screen.findByRole("option", { name: /Senior analyst/ });
    await userEvent.selectOptions(screen.getByLabelText("Career step"), "7");
    await waitFor(() => expect(requested.some((u) => u.pathname.endsWith("/gaps") && u.searchParams.get("step_id") === "7")).toBe(true));
  });

  it("says plainly when no step has a gap or no course fits", async () => {
    renderApp(<Route path="/" element={withToasts(<MyLearningPage />)} />, {
      permissions: ["learning:use"],
      handler: handler(gaps(), recs({ items: [] })),
    });
    expect(await screen.findByText("Nothing to suggest right now")).toBeInTheDocument();
  });

  it("saves a self rating and tells the learner it does not change the level others read", async () => {
    renderApp(<Route path="/" element={withToasts(<MyLearningPage />)} />, { permissions: ["learning:use"], handler: handler(gaps(), recs()) });
    await userEvent.click(await screen.findByRole("button", { name: /Rate a skill/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/does not change the level others read/)).toBeInTheDocument();
    await userEvent.selectOptions(within(dialog).getByLabelText("Skill"), "python");
    await userEvent.selectOptions(within(dialog).getByLabelText("Level"), "4");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save my rating" }));
    await waitFor(() => expect(sent(`${BASE}/assessments`)).toEqual([{ skill_key: "python", level: 4, source: "self", note: null }]));
    expect(await screen.findByText("Your rating is saved")).toBeInTheDocument();
  });

  it("explains a failed skills load", async () => {
    renderApp(<Route path="/" element={withToasts(<MyLearningPage />)} />, {
      permissions: ["learning:use"],
      handler: (url) =>
        url.pathname === `${BASE}/employees/5/skills`
          ? failure(500, "Skills are unavailable.")
          : handler(gaps(), recs())(url),
    });
    expect(await screen.findByText("Skills are unavailable.")).toBeInTheDocument();
  });
});

describe("Team learning", () => {
  const team: Team = {
    members: [
      { employee_id: 11, name: "Ayla Demir", job_title: "Software engineer", skills_count: 5, open_enrolments: 2, passed_courses: 1, expiring_certifications: 1, target_step: "Senior analyst", gap_count: 2, gap_skills: ["Data analysis", "SQL"] },
      { employee_id: 12, name: "Bora Kaya", job_title: "Analyst", skills_count: 3, open_enrolments: 0, passed_courses: 0, expiring_certifications: 0, target_step: null, gap_count: 0, gap_skills: [] },
    ],
    gaps: [{ skill_key: "data_analysis", skill_name: "Data analysis", people: 1, total_gap: 2 }],
  };
  const handler = (url: URL) => {
    if (url.pathname === `${BASE}/team`) return team;
    if (url.pathname === `${BASE}/employees/11/skills`) return [{ skill_key: "python", name: "Python", category: "Engineering", current_level: 3, current_source: "seed", assessed_at: null, self_level: 4, self_assessed_at: "2026-10-02T09:00:00Z" }];
    if (url.pathname === `${BASE}/enrolments`) return [{ id: 9, employee_id: 11, course_key: "py-201", course_title: "Python for production services", skill_name: "Python", hours: 16, program_key: null, status: "enrolled", outcome: null, enrolled_at: "2026-11-01T09:00:00Z", completed_at: null }];
    if (url.pathname === `${BASE}/courses`) return [course()];
    if (url.pathname === `${BASE}/skills`) return [{ key: "python", name: "Python", category: "Engineering" }];
    return [];
  };

  it("lists the shared gaps and every person with text for what needs attention", async () => {
    renderApp(<Route path="/" element={withToasts(<TeamLearningPage />)} />, { permissions: ["learning:use", "learning:team"], handler });
    expect(await screen.findByText("Skills the team lacks")).toBeInTheDocument();
    expect(screen.getByText(/1 person is below the target, 2 levels short in total/)).toBeInTheDocument();
    expect(screen.getByText("1 to renew")).toBeInTheDocument();
    expect(screen.getByText("No target set")).toBeInTheDocument();
    expect(screen.getByText(/2 gaps: Data analysis, SQL/)).toBeInTheDocument();
  });

  it("opens a person, marks a course passed and sets a manager level", async () => {
    renderApp(<Route path="/" element={withToasts(<TeamLearningPage />)} />, { permissions: ["learning:use", "learning:team"], handler });
    await userEvent.click(await screen.findByRole("button", { name: "Open Ayla Demir" }));
    const sheet = await screen.findByRole("dialog");
    expect(await within(sheet).findByText("Own rating 4 of 5")).toBeInTheDocument();
    await userEvent.click(await within(sheet).findByRole("button", { name: "Mark Python for production services as passed" }));
    await waitFor(() => expect(sent(`${BASE}/enrolments/9/complete`)).toEqual([{ outcome: "pass" }]));
    await userEvent.click(within(sheet).getByRole("button", { name: /Assess a skill/ }));
    const form = (await screen.findAllByRole("dialog")).at(-1)!;
    expect(within(form).getByText(/Decision support and analytics read it straight away/)).toBeInTheDocument();
    await userEvent.selectOptions(within(form).getByLabelText("Skill"), "python");
    await userEvent.click(within(form).getByRole("button", { name: "Save level" }));
    await waitFor(() => expect(sent(`${BASE}/assessments`)).toHaveLength(1));
    expect((sent(`${BASE}/assessments`)[0] as { source: string; employee_id: number }).source).toBe("manager");
    expect((sent(`${BASE}/assessments`)[0] as { employee_id: number }).employee_id).toBe(11);
  });

  it("says so when nobody reports to the caller", async () => {
    renderApp(<Route path="/" element={withToasts(<TeamLearningPage />)} />, {
      permissions: ["learning:team"],
      handler: (url) => (url.pathname === `${BASE}/team` ? { members: [], gaps: [] } : []),
    });
    expect(await screen.findByText("No one reports to you")).toBeInTheDocument();
  });

  it("shows the plain 403 explanation when the server refuses", async () => {
    renderApp(<Route path="/" element={withToasts(<TeamLearningPage />)} />, {
      permissions: ["learning:team"],
      handler: (url) => (url.pathname === `${BASE}/team` ? failure(403, "No.") : []),
    });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});

describe("Certifications", () => {
  it("shows the status as words and no revoke control for an employee", async () => {
    renderApp(<Route path="/" element={withToasts(<CertificationsPage />)} />, {
      permissions: ["learning:use"],
      handler: (url) => (url.pathname === `${BASE}/certifications` ? [cert(), cert({ id: 2, type_name: "Data protection essentials", status: "expired", status_text: "Expired 35 days ago", expires_on: "2026-10-20" })] : []),
    });
    expect(await screen.findByText("Expiring in 25 days")).toBeInTheDocument();
    expect(screen.getByText("Expired 35 days ago")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Revoke/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Record certification/ })).toBeNull();
    expect(screen.queryByRole("tab", { name: "Everyone" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "My team" })).toBeNull();
  });

  it("offers team and company views by permission and filters by status on the server", async () => {
    const { requested } = renderApp(<Route path="/" element={withToasts(<CertificationsPage />)} />, {
      permissions: ["learning:use", "learning:team", "learning:manage"],
      handler: (url) => (url.pathname === `${BASE}/certifications` ? [cert({ employee_name: "Ayla Demir" })] : []),
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Everyone" }));
    expect(await screen.findByText("Ayla Demir")).toBeInTheDocument();
    expect(requested.some((u) => u.searchParams.get("scope") === "all")).toBe(true);
    await userEvent.selectOptions(screen.getByLabelText("Status"), "expiring");
    await waitFor(() => expect(requested.some((u) => u.searchParams.get("status") === "expiring")).toBe(true));
  });

  it("lets HR revoke after a confirmation", async () => {
    renderApp(<Route path="/" element={withToasts(<CertificationsPage />)} />, {
      permissions: ["learning:use", "learning:manage"],
      handler: (url) => (url.pathname === `${BASE}/certifications` ? [cert()] : []),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Revoke Workplace first aid for Test User" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/recorded in the audit log/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(sent(`${BASE}/certifications/1/revoke`)).toHaveLength(1));
  });

  it("shows a message when the person has no certifications", async () => {
    renderApp(<Route path="/" element={withToasts(<CertificationsPage />)} />, { permissions: ["learning:use"], handler: () => [] });
    expect(await screen.findByText("You have no certifications on record.")).toBeInTheDocument();
  });
});

describe("Course administration", () => {
  it("shows open and inactive courses with a status word and opens the edit form", async () => {
    renderApp(<Route path="/" element={withToasts(<CoursesAdminPage />)} />, {
      permissions: ["learning:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/courses`) return [course({ enrolled_count: 3, capacity: 10, seats_left: 7 }), course({ key: "py-101", title: "Python basics (retired)", active: false })];
        if (url.pathname === `${BASE}/skills`) return [{ key: "python", name: "Python", category: "Engineering" }];
        return [];
      },
    });
    expect(await screen.findByText("Python basics (retired)")).toBeInTheDocument();
    expect(screen.getByText("Inactive")).toBeInTheDocument();
    expect(screen.getByText("Open")).toBeInTheDocument();
    expect(screen.getByText("3 of 10")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Edit Python for production services" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/The key cannot change/)).toBeInTheDocument();
    expect(within(dialog).queryByLabelText("Key")).toBeNull(); // the key is not editable
  });

  it("adds a course with the key, skill and level the HR user entered", async () => {
    renderApp(<Route path="/" element={withToasts(<CoursesAdminPage />)} />, {
      permissions: ["learning:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/skills`) return [{ key: "python", name: "Python", category: "Engineering" }];
        if (url.pathname === `${BASE}/courses`) return [];
        return course({ key: "py-401", title: "Python at scale" });
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: /Add a course/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Key"), "py-401");
    await userEvent.type(within(dialog).getByLabelText("Title"), "Python at scale");
    await userEvent.selectOptions(await within(dialog).findByLabelText("Skill"), "python");
    await userEvent.click(within(dialog).getByRole("button", { name: "Add course" }));
    await waitFor(() => expect(sent(`${BASE}/courses`)).toHaveLength(1));
    expect(sent(`${BASE}/courses`)[0]).toMatchObject({ key: "py-401", title: "Python at scale", skill_key: "python", target_level: 3, active: true });
  });

  it("shows the server's refusal inside the form", async () => {
    let posting = false;
    renderApp(<Route path="/" element={withToasts(<CoursesAdminPage />)} />, {
      permissions: ["learning:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/skills`) return [{ key: "python", name: "Python", category: "Engineering" }];
        return posting ? failure(409, "A course with this key exists.") : [];
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: /Add a course/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Key"), "py-201");
    await userEvent.type(within(dialog).getByLabelText("Title"), "Duplicate");
    await userEvent.selectOptions(await within(dialog).findByLabelText("Skill"), "python");
    posting = true;
    await userEvent.click(within(dialog).getByRole("button", { name: "Add course" }));
    expect(await within(dialog).findByText("A course with this key exists.")).toBeInTheDocument();
  });

  it("lists programs and says when there are none", async () => {
    renderApp(<Route path="/" element={withToasts(<CoursesAdminPage />)} />, {
      permissions: ["learning:manage"],
      handler: () => [],
    });
    await userEvent.click(await screen.findByRole("tab", { name: /Programs/ }));
    expect(await screen.findByText("No programs yet")).toBeInTheDocument();
  });
});
