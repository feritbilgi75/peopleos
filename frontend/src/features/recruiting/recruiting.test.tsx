import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ToastProvider } from "@/components/ui/Toast";
import { ApplicationPage } from "@/features/recruiting/ApplicationPage";
import { CandidatesPage } from "@/features/recruiting/CandidatesPage";
import { InterviewsPage } from "@/features/recruiting/InterviewsPage";
import { NewRequisitionPage } from "@/features/recruiting/NewRequisitionPage";
import { RecruitingPage } from "@/features/recruiting/RecruitingPage";
import { RequisitionPage } from "@/features/recruiting/RequisitionPage";
import { failure, renderApp } from "@/test/render";
import type {
  Application,
  MyInterview,
  Pipeline,
  Requisition,
  RequisitionSummary,
  Screening,
} from "@/services/talent/recruiting";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/talent/recruiting";

/** The JSON bodies sent with POST or PATCH to one path, oldest first. */
function sent(path: string): unknown[] {
  const calls = (globalThis.fetch as unknown as { mock: { calls: [URL | string, RequestInit | undefined][] } }).mock.calls;
  return calls
    .filter(([u, init]) => new URL(String(u), "http://localhost").pathname === path && init?.method !== "GET" && init?.body)
    .map(([, init]) => JSON.parse(String(init?.body)));
}

const summary = (over: Partial<RequisitionSummary> = {}): RequisitionSummary => ({
  id: 1,
  title: "Senior backend engineer",
  department_id: 2,
  department_name: "Engineering",
  hiring_manager_employee_id: 7,
  hiring_manager_name: "Mert Kaya",
  headcount: 2,
  hired_count: 1,
  status: "open",
  visibility: "external",
  created_at: "2026-11-01T09:00:00Z",
  applicants: 12,
  stage_counts: [
    { stage: "applied", count: 5 },
    { stage: "interview", count: 3 },
    { stage: "offer", count: 1 },
  ],
  ...over,
});

const screening = (over: Partial<Screening> = {}): Screening => ({
  id: 1,
  score: 62.5,
  rules_version: "kw-1",
  computed_at: "2026-11-24T09:00:00Z",
  matched_weight: 5,
  total_weight: 8,
  missing_required: ["Kubernetes"],
  note: null,
  terms: [
    { kind: "skill", label: "Python", weight: 3, required: false, matched: true, matched_on: "fastapi", snippets: ["built FastAPI services for five years"] },
    { kind: "skill", label: "SQL", weight: 2, required: false, matched: true, matched_on: "SQL", snippets: ["tuned SQL queries"] },
    { kind: "skill", label: "Kubernetes", weight: 3, required: true, matched: false, matched_on: null, snippets: [] },
  ],
  ...over,
});

const application = (over: Partial<Application> = {}): Application => ({
  id: 9,
  requisition_id: 1,
  requisition_title: "Senior backend engineer",
  requisition_status: "open",
  applicant_name: "Nora Brandt",
  applicant_kind: "candidate",
  candidate: { id: 3, display_name: "Nora Brandt", email: "nora@mail.example", source: "referral", created_at: "2026-11-01T09:00:00Z", retain_until: null, erased: false },
  stage: "offer",
  cv_text: "Backend engineer with FastAPI and SQL.",
  cv_file: null,
  can_edit_cv: true,
  applied_at: "2026-11-02T09:00:00Z",
  updated_at: "2026-11-20T09:00:00Z",
  history: [
    { from_stage: null, to_stage: "applied", reason: null, at: "2026-11-02T09:00:00Z" },
    { from_stage: "applied", to_stage: "screening", reason: null, at: "2026-11-05T09:00:00Z" },
  ],
  screening: screening(),
  interviews: [],
  decision: null,
  allowed_moves: ["rejected", "withdrawn"],
  can_screen: true,
  can_move: true,
  can_schedule: false,
  can_decide: true,
  ...over,
});

const requisition = (over: Partial<Requisition> = {}): Requisition => ({
  id: 1,
  title: "Senior backend engineer",
  department_id: 2,
  department_name: "Engineering",
  position_id: null,
  position_title: null,
  hiring_manager_employee_id: 7,
  hiring_manager_name: "Mert Kaya",
  headcount: 2,
  hired_count: 0,
  status: "open",
  visibility: "external",
  rejection_reason: null,
  created_by_me: false,
  created_at: "2026-11-01T09:00:00Z",
  opened_at: "2026-11-03T09:00:00Z",
  closed_at: null,
  skills: [{ skill_key: "python", skill_name: "Python", min_level: 4, weight: 4, required: true }],
  keywords: [{ term: "kubernetes", weight: 2 }],
  stage_counts: [],
  can_edit: false,
  can_submit: false,
  can_approve: false,
  can_change_status: false,
  can_add_application: false,
  ...over,
});

const column = (stage: string, apps: Pipeline["columns"][number]["applications"] = []) => ({ stage, count: apps.length, applications: apps });
const card = (id: number, name: string, over = {}) => ({
  id, applicant_name: name, applicant_kind: "candidate", stage: "screening", applied_at: "2026-11-02T09:00:00Z",
  updated_at: "2026-11-05T09:00:00Z", latest_score: 75, interviews: 0, allowed_moves: ["interview", "rejected", "withdrawn"], ...over,
});

describe("Requisition list", () => {
  it("shows every status as text and links to the requisition", async () => {
    renderApp(<Route path="/" element={<RecruitingPage />} />, {
      permissions: ["recruit:read", "recruit:requisition:create"],
      handler: (url) =>
        url.pathname === `${BASE}/requisitions`
          ? [summary(), summary({ id: 2, title: "Payroll analyst", status: "pending", applicants: 0, stage_counts: [] }), summary({ id: 3, title: "Old role", status: "closed" })]
          : [],
    });
    const link = await screen.findByRole("link", { name: "Senior backend engineer" });
    expect(link).toHaveAttribute("href", "/recruiting/requisitions/1");
    const table = screen.getByRole("table", { name: "Requisitions" });
    expect(within(table).getByText("Open")).toBeInTheDocument();
    expect(within(table).getByText("Waiting for approval")).toBeInTheDocument();
    expect(within(table).getByText("Closed")).toBeInTheDocument();
    // The pipeline is a sentence, with numbers.
    expect(screen.getAllByText("12 applicants, 3 in interview, 1 at offer")).toHaveLength(2);
    expect(screen.getByText("No applicants yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /New requisition/ })).toBeInTheDocument();
    expect(link.closest(".enter")).not.toBeNull(); // the list eases in
  });

  it("filters by status and says when a view is empty", async () => {
    renderApp(<Route path="/" element={<RecruitingPage />} />, {
      permissions: ["recruit:read"],
      handler: () => [summary(), summary({ id: 2, title: "Payroll analyst", status: "pending" })],
    });
    await screen.findByRole("link", { name: "Payroll analyst" });
    await userEvent.click(screen.getByRole("tab", { name: /Needs approval/ }));
    expect(screen.queryByRole("link", { name: "Senior backend engineer" })).toBeNull();
    expect(screen.getByRole("link", { name: "Payroll analyst" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /On hold/ }));
    expect(screen.getByText("No requisitions in this view.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /New requisition/ })).toBeNull(); // no create permission
  });

  it("shows an empty state, and an error with a way to retry", async () => {
    renderApp(<Route path="/" element={<RecruitingPage />} />, { permissions: ["recruit:read"], handler: () => [] });
    expect(await screen.findByText("No requisitions yet")).toBeInTheDocument();
    cleanup();
    renderApp(<Route path="/" element={<RecruitingPage />} />, { permissions: ["recruit:read"], handler: () => failure(500, "Database is busy.") });
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("explains a refused role in plain words", async () => {
    renderApp(<Route path="/" element={<RecruitingPage />} />, { permissions: ["recruit:read"], handler: () => failure(403, "no") });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});

describe("Screening result", () => {
  it("shows the score with every matched and missing term and the words around them", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read"],
      handler: () => application(),
    });
    expect(await screen.findByText("62.5 of 100")).toBeInTheDocument();
    expect(screen.getByText(/A screening aid, not a decision/)).toBeInTheDocument();
    expect(screen.getByText(/Found terms carry 5 of 8 weight/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: /Every term/ });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(4); // header and three terms
    expect(within(rows[1]!).getByText("Found")).toBeInTheDocument();
    expect(within(rows[3]!).getByText("Missing, required")).toBeInTheDocument();
    expect(screen.getAllByText(/built FastAPI services for five years/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Matched on “fastapi”/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Required but not found: Kubernetes. This is a note for the reader. It does not reject anyone./)).toBeInTheDocument();
  });

  it("says the CV was not screened yet, and runs the screening on request", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read"],
      handler: (url) => (url.pathname.endsWith("/screen") ? screening() : application({ screening: null })),
    });
    expect(await screen.findByText(/Not screened yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Run screening/ }));
    expect(sent(`${BASE}/applications/9/screen`)).toHaveLength(0); // POST without a body
    expect(
      (globalThis.fetch as unknown as { mock: { calls: [URL | string, RequestInit][] } }).mock.calls.some(
        ([u, i]) => String(u).endsWith("/screen") && i.method === "POST",
      ),
    ).toBe(true);
  });

  it("says an empty CV has no text to screen", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read"],
      handler: () => application({ screening: screening({ score: 0, matched_weight: 0, missing_required: [], note: "No text to screen." }) }),
    });
    expect(await screen.findByText("No text to screen.")).toBeInTheDocument();
    expect(screen.getByText("0.0 of 100")).toBeInTheDocument();
  });
});

describe("CV file", () => {
  const calls = () => (globalThis.fetch as unknown as { mock: { calls: [URL | string, RequestInit | undefined][] } }).mock.calls;
  const pdf = () => new File(["%PDF-1.7 fictional"], "nora-cv.pdf", { type: "application/pdf" });
  const withFile = (over: Partial<Application> = {}) =>
    application({
      cv_text: "Nora Brandt. Python, Kubernetes and SQL.",
      cv_file: { filename: "nora-cv.pdf", content_type: "application/pdf", size_bytes: 20480, pages: 2, text_truncated: false, uploaded_at: "2026-11-25T09:00:00Z" },
      ...over,
    });

  it("uploads a file as multipart, then shows the file and the text read from it", async () => {
    let current = application();
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read", "recruit:manage"],
      handler: (url) => {
        if (url.pathname.endsWith("/cv")) current = withFile();
        return current;
      },
    });
    await userEvent.upload(await screen.findByLabelText("Upload a CV file"), pdf());
    await userEvent.click(screen.getByRole("button", { name: /Upload/ }));
    expect(await screen.findByText("Text read from the file")).toBeInTheDocument();
    expect(screen.getByText("nora-cv.pdf")).toBeInTheDocument();
    expect(screen.getByText(/PDF, 20 KB, 2 pages/)).toBeInTheDocument();
    expect(screen.getByText("Nora Brandt. Python, Kubernetes and SQL.")).toBeInTheDocument();
    expect(screen.getByText(/Screen again to score the new text/)).toBeInTheDocument();
    const post = calls().find(([u, i]) => String(u).endsWith(`${BASE}/applications/9/cv`) && i?.method === "POST");
    expect(post?.[1]?.body).toBeInstanceOf(FormData);
    expect(((post?.[1]?.body as FormData).get("file") as File).name).toBe("nora-cv.pdf");
  });

  it("refuses a wrong file type in the browser without a request", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, { at: "/a/9", permissions: ["recruit:read"], handler: () => application() });
    const input = await screen.findByLabelText("Upload a CV file");
    await userEvent.setup({ applyAccept: false }).upload(input, new File(["PK"], "cv.docx"));
    await userEvent.click(screen.getByRole("button", { name: /Upload/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only .txt and text-based .pdf files are accepted.");
    expect(calls().some(([u]) => String(u).endsWith("/cv"))).toBe(false);
  });

  it("shows the server's reason when a PDF is refused", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read"],
      handler: (url) => (url.pathname.endsWith("/cv") ? failure(422, "The PDF has no text layer (for example a scan).") : application()),
    });
    await userEvent.upload(await screen.findByLabelText("Upload a CV file"), pdf());
    await userEvent.click(screen.getByRole("button", { name: /Upload/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The PDF has no text layer");
  });

  it("lets HR correct the extracted text", async () => {
    let current = withFile();
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read", "recruit:manage"],
      handler: (url) => {
        if (url.pathname.endsWith("/cv-text")) current = withFile({ cv_text: "Python and SQL." });
        return current;
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: /Correct text/ }));
    const box = screen.getByLabelText("CV text");
    await userEvent.clear(box);
    await userEvent.type(box, "Python and SQL.");
    await userEvent.click(screen.getByRole("button", { name: "Save text" }));
    expect(sent(`${BASE}/applications/9/cv-text`)).toEqual([{ cv_text: "Python and SQL." }]);
    expect(await screen.findByText("Python and SQL.")).toBeInTheDocument();
  });

  it("offers no upload or edit once the candidate is erased", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read", "recruit:manage"],
      handler: () => application({ cv_text: "", can_edit_cv: false }),
    });
    expect(await screen.findByText("No CV text.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Upload a CV file")).toBeNull();
    expect(screen.queryByRole("button", { name: /Add text/ })).toBeNull();
  });
});

describe("Hire decision", () => {
  it("hides the decision button without recruit:decide, even when the server says it is possible", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read", "recruit:manage"],
      handler: () => application({ can_decide: true }),
    });
    await screen.findByText("62.5 of 100");
    expect(screen.queryByRole("button", { name: /Record decision/ })).toBeNull();
  });

  it("shows the button with recruit:decide and sends a reasoned decision", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read", "recruit:decide"],
      handler: (url) => (url.pathname.endsWith("/decision") ? application({ stage: "hired" }) : application()),
    });
    await userEvent.click(await screen.findByRole("button", { name: /Record decision/ }));
    const dialog = await screen.findByRole("dialog");
    const submit = within(dialog).getByRole("button", { name: "Record the hire" });
    expect(submit).toBeDisabled(); // needs a start date and a reason
    await userEvent.type(within(dialog).getByLabelText("Start date"), "2026-12-15");
    await userEvent.type(within(dialog).getByLabelText("Reason"), "Best fit for the team.");
    expect(submit).toBeEnabled();
    await userEvent.click(submit);
    const bodies = sent(`${BASE}/applications/9/decision`);
    expect(bodies).toEqual([{ outcome: "hire", reason: "Best fit for the team.", start_date: "2026-12-15" }]);
  });

  it("does not offer the button once a decision exists", async () => {
    renderApp(<Route path="/a/:id" element={<ApplicationPage />} />, {
      at: "/a/9",
      permissions: ["recruit:read", "recruit:decide"],
      handler: () =>
        application({
          stage: "hired",
          can_decide: false,
          allowed_moves: [],
          can_move: false,
          decision: { outcome: "hire", reason: "Strong fit.", start_date: "2026-12-15", decided_at: "2026-11-25T09:00:00Z" },
        }),
    });
    expect(await screen.findByText(/Hired on 25 Nov 2026, starts 15 Dec 2026/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Record decision/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Move" })).toBeNull();
  });
});

describe("Pipeline board", () => {
  const board = (over: Partial<Pipeline> = {}): Pipeline => ({
    requisition: requisition(),
    columns: [
      column("applied"),
      column("screening", [card(21, "Kofi Mensah")]),
      column("interview", [card(22, "Aiko Tanaka", { stage: "interview", latest_score: null, allowed_moves: ["offer", "rejected", "withdrawn"] })]),
      column("offer"), column("hired"), column("rejected"), column("withdrawn"),
    ],
    ...over,
  });

  it("shows one column per stage and a score with its reason link", async () => {
    renderApp(<Route path="/r/:id" element={<RequisitionPage />} />, {
      at: "/r/1",
      permissions: ["recruit:read", "recruit:manage"],
      handler: () => board(),
    });
    expect(await screen.findByRole("region", { name: "Screening, 1 application" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Applied, 0 applications" })).toBeInTheDocument();
    const kofi = screen.getByRole("link", { name: "Kofi Mensah" }).closest("li")!;
    expect(within(kofi).getByText(/Screening match 75.0 of 100/)).toBeInTheDocument();
    expect(within(kofi).getByRole("link", { name: "see why" })).toBeInTheDocument();
    expect(within(screen.getByRole("link", { name: "Aiko Tanaka" }).closest("li")!).getByText("Not screened")).toBeInTheDocument();
  });

  it("moves a candidate with the keyboard only, using only the moves the server allows", async () => {
    renderApp(<Route path="/r/:id" element={<RequisitionPage />} />, {
      at: "/r/1",
      permissions: ["recruit:read", "recruit:manage"],
      handler: (url) => (url.pathname.endsWith("/stage") ? application({ stage: "interview" }) : board()),
    });
    const move = await screen.findByRole("button", { name: "Move Kofi Mensah" });
    move.focus();
    await userEvent.keyboard("{Enter}");
    const items = await screen.findAllByRole("menuitem");
    expect(items.map((i) => i.textContent)).toEqual(["Move to interview", "Reject…", "Mark as withdrawn…"]);
    await userEvent.keyboard("{Enter}"); // the first item is focused
    expect(sent(`${BASE}/applications/21/stage`)).toEqual([{ stage: "interview", reason: null }]);
  });

  it("asks for a reason before it rejects a candidate", async () => {
    renderApp(<Route path="/r/:id" element={<RequisitionPage />} />, {
      at: "/r/1",
      permissions: ["recruit:read", "recruit:manage"],
      handler: (url) => (url.pathname.endsWith("/stage") ? application({ stage: "rejected" }) : board()),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Move Kofi Mensah" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Reject…" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Reject" });
    expect(confirm).toBeDisabled();
    expect(sent(`${BASE}/applications/21/stage`)).toHaveLength(0);
    await userEvent.type(within(dialog).getByLabelText("Reason"), "Not enough Python.");
    await userEvent.click(confirm);
    expect(sent(`${BASE}/applications/21/stage`)).toEqual([{ stage: "rejected", reason: "Not enough Python." }]);
  });

  it("offers no Move button when the server allows no move", async () => {
    renderApp(<Route path="/r/:id" element={<RequisitionPage />} />, {
      at: "/r/1",
      permissions: ["recruit:read"],
      handler: () => board({ columns: [column("screening", [card(21, "Kofi Mensah", { allowed_moves: [] })])] }),
    });
    await screen.findByRole("link", { name: "Kofi Mensah" });
    expect(screen.queryByRole("button", { name: /^Move / })).toBeNull();
  });

  it("tells a manager who only sees counts that the people are hidden", async () => {
    renderApp(<Route path="/r/:id" element={<RequisitionPage />} />, {
      at: "/r/1",
      permissions: ["recruit:read"],
      handler: () => board({ columns: [{ stage: "screening", count: 3, applications: [] }] }),
    });
    expect(await screen.findByText(/You see the counts only/)).toBeInTheDocument();
    expect(screen.getByText("Hidden from you.")).toBeInTheDocument();
  });

  it("shows the approval buttons only when the server allows them, with the reason for a returned draft", async () => {
    renderApp(<Route path="/r/:id" element={<RequisitionPage />} />, {
      at: "/r/1",
      permissions: ["recruit:read", "recruit:manage"],
      handler: () => board({ requisition: requisition({ status: "pending", can_approve: true, columns: undefined } as Partial<Requisition>) }),
    });
    expect(await screen.findByRole("button", { name: /Approve/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Send back/ })).toBeInTheDocument();
    expect(screen.getByText(/Candidates can apply once HR approves/)).toBeInTheDocument();
    cleanup();
    renderApp(<Route path="/r/:id" element={<RequisitionPage />} />, {
      at: "/r/1",
      permissions: ["recruit:read", "recruit:requisition:create"],
      handler: () => board({ requisition: requisition({ status: "draft", rejection_reason: "Headcount is not budgeted.", can_edit: true, can_submit: true }) }),
    });
    expect(await screen.findByText(/HR sent this back: Headcount is not budgeted./)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Approve/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Send for approval/ })).toBeInTheDocument();
  });
});

describe("My interviews", () => {
  const mine = (over: Partial<MyInterview> = {}): MyInterview => ({
    id: 5,
    kind: "technical",
    scheduled_at: "2026-11-30T10:00:00Z",
    duration_min: 60,
    status: "scheduled",
    candidate_name: "Nora Brandt",
    requisition_title: "Senior backend engineer",
    required_skills: ["Python", "SQL"],
    cv_text: "Backend engineer with FastAPI.",
    my_feedback: null,
    can_submit: true,
    ...over,
  });

  it("shows the summary and sends structured feedback once every rating is chosen", async () => {
    renderApp(<Route path="/" element={<InterviewsPage />} />, {
      permissions: ["recruit:interview"],
      handler: (url) => (url.pathname.endsWith("/feedback") ? {} : [mine()]),
    });
    expect(await screen.findByText("Nora Brandt")).toBeInTheDocument();
    expect(screen.getByText(/Skills for this role: Python, SQL/)).toBeInTheDocument();
    const send = screen.getByRole("button", { name: "Send feedback" });
    expect(send).toBeDisabled();
    for (const [label, n] of [["Technical skill", 4], ["Communication", 5], ["Collaboration", 4], ["Motivation", 3]] as const) {
      await userEvent.click(screen.getByLabelText(`${label}: ${n} of 5`));
    }
    await userEvent.selectOptions(screen.getByLabelText("Your recommendation"), "yes");
    await userEvent.type(screen.getByLabelText("Comments"), "Clear thinker.");
    expect(send).toBeEnabled();
    await userEvent.click(send);
    expect(sent(`${BASE}/interviews/5/feedback`)).toEqual([
      { ratings: { technical: 4, communication: 5, collaboration: 4, motivation: 3 }, recommendation: "yes", notes: "Clear thinker." },
    ]);
  });

  it("lets the rating radios move with the arrow keys", async () => {
    renderApp(<Route path="/" element={<InterviewsPage />} />, { permissions: ["recruit:interview"], handler: () => [mine()] });
    const first = await screen.findByLabelText("Technical skill: 1 of 5");
    first.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByLabelText("Technical skill: 2 of 5")).toBeChecked();
  });

  it("shows sent feedback instead of the form, and a cancelled interview without one", async () => {
    renderApp(<Route path="/" element={<InterviewsPage />} />, {
      permissions: ["recruit:interview"],
      handler: () => [
        mine({
          can_submit: false,
          my_feedback: {
            id: 1, interview_id: 5, panelist_employee_id: 3, panelist_name: "Ayla Demir",
            ratings: { technical: 4, communication: 5, collaboration: 4, motivation: 3 },
            recommendation: "strong_yes", notes: "Hire.", submitted_at: "2026-11-30T12:00:00Z",
          },
        }),
        mine({ id: 6, status: "cancelled", can_submit: false, candidate_name: "Kofi Mensah" }),
      ],
    });
    expect(await screen.findByText("Your feedback was sent")).toBeInTheDocument();
    expect(screen.getByText("Strong yes")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send feedback" })).toBeNull();
    expect(screen.getByText(/This interview was cancelled/)).toBeInTheDocument();
  });

  it("shows an empty state when the person is on no panel", async () => {
    renderApp(<Route path="/" element={<InterviewsPage />} />, { permissions: ["recruit:interview"], handler: () => [] });
    expect(await screen.findByText("No interviews for you")).toBeInTheDocument();
  });
});

describe("New requisition", () => {
  it("asks for the missing pieces before it sends anything", async () => {
    renderApp(<Route path="/" element={<NewRequisitionPage />} />, {
      permissions: ["recruit:requisition:create", "directory:read"],
      handler: (url) => {
        if (url.pathname === "/api/v1/directory/departments") return [{ id: 2, name: "Engineering", code: "ENG", head_employee_id: 1 }];
        if (url.pathname === `${BASE}/skills`) return [{ key: "python", name: "Python", category: "Engineering" }];
        if (url.pathname === "/api/v1/directory/employees") return { items: [], total: 0, limit: 30, offset: 0 };
        return [];
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Save draft" }));
    expect(await screen.findByText(/Give the role a title/)).toBeInTheDocument();
    expect(sent(`${BASE}/requisitions`)).toHaveLength(0);
    await userEvent.type(screen.getByLabelText("Job title"), "Backend engineer");
    await userEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(await screen.findByText("Choose a department.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add a skill" })).toBeInTheDocument();
  });
});

describe("Candidate erasure", () => {
  const row = { id: 3, display_name: "Nora Brandt", email: "nora@mail.example", source: "referral", created_at: "2026-11-01T09:00:00Z", applications: 1, retain_until: "2026-10-01", erased: false };
  const detail = (over: Record<string, unknown> = {}) => ({
    candidate: { id: 3, display_name: "Nora Brandt", email: "nora@mail.example", source: "referral", created_at: "2026-11-01T09:00:00Z", retain_until: "2026-10-01", erased: false },
    applications: [{ application_id: 9, requisition_id: 1, requisition_title: "Senior backend engineer", stage: "rejected", applied_at: "2026-11-02T09:00:00Z" }],
    can_erase: true,
    erase_blocked_reason: null,
    ...over,
  });
  const page = (el: React.ReactNode) => <Route path="/" element={<ToastProvider>{el}</ToastProvider>} />;

  it("lists candidates past the keep-until date and erases one only after a confirmation that says it cannot be undone", async () => {
    const { requested } = renderApp(page(<CandidatesPage />), {
      permissions: ["recruit:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/candidates`) return { items: [row], total: 1, limit: 25, offset: 0 };
        if (url.pathname === `${BASE}/candidates/3/erase`) return detail({ can_erase: false, erase_blocked_reason: "already_erased" });
        if (url.pathname === `${BASE}/candidates/3`) return detail();
        return null;
      },
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Keep-until date passed" }));
    await screen.findByText("1 Oct 2026");
    expect(requested.some((u) => u.pathname === `${BASE}/candidates` && u.searchParams.get("retention") === "ended")).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Nora Brandt" }));
    await userEvent.click(await screen.findByRole("button", { name: "Erase personal data" }));
    const confirm = await screen.findByRole("dialog", { name: "Erase this candidate's personal data?" });
    expect(within(confirm).getByText("This cannot be undone.")).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.endsWith("/erase"))).toBe(false);
    await userEvent.click(within(confirm).getByRole("button", { name: "Erase for good" }));
    expect(await screen.findByText("Candidate data erased")).toBeInTheDocument();
    expect(requested.filter((u) => u.pathname === `${BASE}/candidates/3/erase`)).toHaveLength(1);
  });

  it("says why a hired candidate cannot be erased and offers no button", async () => {
    renderApp(page(<CandidatesPage />), {
      permissions: ["recruit:manage"],
      handler: (url) => {
        if (url.pathname === `${BASE}/candidates`) return { items: [row], total: 1, limit: 25, offset: 0 };
        if (url.pathname === `${BASE}/candidates/3`) return detail({ can_erase: false, erase_blocked_reason: "candidate_hired" });
        return null;
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Nora Brandt" }));
    expect(await screen.findByText(/This person was hired/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Erase personal data" })).toBeNull();
  });
});
