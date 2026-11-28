import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { FeedbackPage } from "@/features/performance/FeedbackPage";
import { failure, renderApp, type Handler } from "@/test/render";
import type { Cycle, Note, PendingRequest, SentRequest, Summary360 } from "@/services/talent/performance";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/talent/performance";

/** The method of the request being answered right now (the stub records the call first). */
const methodNow = () => (vi.mocked(fetch).mock.calls.at(-1)?.[1]?.method ?? "GET").toString();

/** JSON bodies sent to `path` with POST, in order. */
function posted(path: string): unknown[] {
  return vi
    .mocked(fetch)
    .mock.calls.filter(([url, init]) => new URL(String(url), "http://localhost").pathname === path && init?.method === "POST")
    .map(([, init]) => JSON.parse(String(init?.body)));
}

const person = (id: number, first: string, last: string, title = "Engineer") => ({
  id,
  first_name: first,
  last_name: last,
  job_title: title,
  department_id: 1,
  department_name: "Engineering",
  work_email: `${first.toLowerCase()}@corvane.example`,
  location: "Istanbul",
  manager_id: null,
});
const PEOPLE = [person(11, "Ravi", "Shah"), person(12, "Lena", "Moss"), person(13, "Omar", "Reyes"), person(14, "Iris", "Vale")];

const cycle = (over: Partial<Cycle> = {}): Cycle => ({
  id: 3,
  name: "2026 annual review",
  period_start: "2026-01-01",
  period_end: "2026-12-31",
  status: "self_review",
  self_due: "2026-12-10",
  manager_due: "2026-12-20",
  released_at: null,
  next_status: "manager_review",
  open_actions: ["goal_setting", "self_review", "feedback"],
  ...over,
});

const pending = (over: Partial<PendingRequest> = {}): PendingRequest => ({
  id: 7,
  cycle_id: 3,
  cycle_name: "2026 annual review",
  subject_employee_id: 21,
  subject_name: "Mina Park",
  subject_job_title: "Designer",
  due_on: "2026-12-05",
  ...over,
});

const META = {
  cycle: cycle(),
  competencies: [
    { key: "delivery", label: "Delivery" },
    { key: "collaboration", label: "Collaboration" },
  ],
  scale: [
    { value: 1, label: "Needs improvement" },
    { value: 2, label: "Partly meets expectations" },
    { value: 3, label: "Meets expectations" },
    { value: 4, label: "Exceeds expectations" },
    { value: 5, label: "Outstanding" },
  ],
  self_review: null,
  manager_review: null,
  result: null,
  goal_progress_pct: null,
  can_edit: true,
};

const sent = (over: Partial<SentRequest> = {}): SentRequest => ({
  cycle_id: 3,
  cycle_name: "2026 annual review",
  subject_employee_id: 5,
  subject_name: "Test User",
  provider_names: ["Ravi Shah", "Lena Moss", "Omar Reyes"],
  requested: 3,
  answered: null,
  minimum: 3,
  ...over,
});

const summary = (over: Partial<Summary360> = {}): Summary360 => ({
  cycle_id: 3,
  subject_employee_id: 5,
  subject_name: "Test User",
  responses: 4,
  minimum: 3,
  suppressed: false,
  averages: [
    { key: "delivery", label: "Delivery", average: 4.25 },
    { key: "ownership", label: "Ownership", average: 3.5 },
  ],
  overall_average: 3.9,
  comments: ["Clear plans and steady follow-through.", "Could delegate more."],
  ...over,
});

const note = (id: number, text: string, over: Partial<Note> = {}): Note => ({
  id,
  from_employee_id: 11,
  from_name: "Ravi Shah",
  to_employee_id: 5,
  to_name: "Test User",
  kind: "note",
  text,
  visibility: "private",
  created_at: "2026-11-20T10:00:00Z",
  ...over,
});

/** Answers the endpoints every test needs; `extra` is asked first. */
function stub(extra: Handler = () => undefined): Handler {
  return (url) => {
    const special = extra(url);
    if (special !== undefined) return special;
    if (url.pathname.startsWith(`${BASE}/feedback/360/`)) return failure(403, "No access.");
    switch (url.pathname) {
      case `${BASE}/feedback/requests/mine`:
        return [];
      case `${BASE}/feedback/requests/sent`:
        return [];
      case `${BASE}/cycles`:
        return [cycle()];
      case "/api/v1/directory/employees":
        return { items: PEOPLE, total: PEOPLE.length, limit: 30, offset: 0, data_notice: "" };
      case `${BASE}/feedback/notes`:
        return { items: [], total: 0, limit: 30, offset: 0 };
      default:
        return [];
    }
  };
}

const page = (at: string, handler: Handler, permissions = ["performance:use"]) =>
  renderApp(<Route path="/" element={<FeedbackPage />} />, { at, permissions, handler });

describe("To answer", () => {
  it("lists the requests and sends an anonymous answer", async () => {
    page(
      "/",
      stub((url) => {
        if (url.pathname === `${BASE}/feedback/requests/mine`) return [pending()];
        if (url.pathname === `${BASE}/reviews/3/self`) return META;
        if (url.pathname === `${BASE}/feedback/requests/7/respond`) return new Response(null, { status: 204 });
        return undefined;
      }),
    );
    expect(await screen.findByText("Mina Park")).toBeInTheDocument();
    expect(screen.getByText(/Designer\. 2026 annual review\./)).toBeInTheDocument();
    expect(screen.getByText("Answer by 5 Dec 2026")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Answer feedback about Mina Park" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Your answer is anonymous\. Nothing links it to you\./)).toBeInTheDocument();
    const send = within(dialog).getByRole("button", { name: "Send answer" });
    await waitFor(() => expect(within(dialog).getByRole("radio", { name: "Delivery: 4, Exceeds expectations" })).toBeInTheDocument());
    expect(send).toBeDisabled(); // no rating yet
    await userEvent.click(within(dialog).getByRole("radio", { name: "Delivery: 4, Exceeds expectations" }));
    expect(send).toBeEnabled();
    await userEvent.type(within(dialog).getByLabelText("Comments (optional)"), "Clear and steady.");
    await userEvent.click(send);

    await waitFor(() => expect(posted(`${BASE}/feedback/requests/7/respond`)).toHaveLength(1));
    expect(posted(`${BASE}/feedback/requests/7/respond`)[0]).toEqual({ ratings: { delivery: 4 }, comments: "Clear and steady." });
  });

  it("shows the server message when the request was already answered", async () => {
    page(
      "/",
      stub((url) => {
        if (url.pathname === `${BASE}/feedback/requests/mine`) return [pending()];
        if (url.pathname === `${BASE}/reviews/3/self`) return META;
        if (url.pathname === `${BASE}/feedback/requests/7/respond`) return failure(409, "You already answered this request.");
        return undefined;
      }),
    );
    await userEvent.click(await screen.findByRole("button", { name: "Answer feedback about Mina Park" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(await within(dialog).findByRole("radio", { name: "Delivery: 3, Meets expectations" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Send answer" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("You already answered this request.");
  });

  it("explains an empty list, a failed load and the loading state", async () => {
    page("/", stub());
    expect(document.querySelector(".animate-pulse")).not.toBeNull(); // loading skeleton
    expect(await screen.findByText("Nothing to answer")).toBeInTheDocument();
    cleanup();
    page("/", stub((url) => (url.pathname === `${BASE}/feedback/requests/mine` ? failure(500, "Database is busy.") : undefined)));
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("counts the open requests on the tab and lets the content ease in", async () => {
    page("/", stub((url) => (url.pathname === `${BASE}/feedback/requests/mine` ? [pending(), pending({ id: 8, subject_name: "Joe Lin" })] : undefined)));
    const tab = await screen.findByRole("tab", { name: /To answer/ });
    await waitFor(() => expect(tab).toHaveTextContent("2"));
    expect(screen.getByRole("tabpanel", { name: "To answer" })).toHaveClass("enter");
    expect((await screen.findByText("Joe Lin")).closest("li")).toHaveClass("enter");
  });
});

describe("Your requests", () => {
  async function openDialog(handler: Handler = stub()) {
    page("/?tab=requests", handler);
    await userEvent.click(await screen.findByRole("button", { name: "Ask for 360 feedback" }));
    return screen.findByRole("dialog");
  }

  it("keeps Send closed below three people and sends the three chosen ids", async () => {
    const dialog = await openDialog(
      stub((url) => (url.pathname === `${BASE}/feedback/requests` ? { created: 3 } : undefined)),
    );
    const send = within(dialog).getByRole("button", { name: "Send requests" });
    expect(within(dialog).getByText(/0 chosen\. 3 to 8 people\./)).toBeInTheDocument();
    await within(dialog).findByRole("button", { name: "Add Ravi Shah" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Add Ravi Shah" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Add Lena Moss" }));
    expect(within(dialog).getByText(/2 chosen/)).toBeInTheDocument();
    expect(send).toBeDisabled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Add Omar Reyes" }));
    expect(send).toBeEnabled();

    // A chip can be removed again.
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove Omar Reyes" }));
    expect(send).toBeDisabled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Add Omar Reyes" }));
    await userEvent.click(send);

    await waitFor(() => expect(posted(`${BASE}/feedback/requests`)).toHaveLength(1));
    const body = posted(`${BASE}/feedback/requests`)[0] as { cycle_id: number; provider_employee_ids: number[]; subject_employee_id?: number };
    expect(body.provider_employee_ids).toEqual([11, 12, 13]);
    expect(body.cycle_id).toBe(3);
    expect(body.subject_employee_id).toBeUndefined(); // empty means the person asking
  });

  it("stops at eight people and lists only cycles that are open for feedback", async () => {
    const many = Array.from({ length: 9 }, (_, i) => person(30 + i, `Pat${i}`, "Lee"));
    const dialog = await openDialog(
      stub((url) => {
        if (url.pathname === `${BASE}/cycles`) {
          return [cycle(), cycle({ id: 2, name: "Closed review", status: "calibration", open_actions: ["calibrate"] })];
        }
        if (url.pathname === "/api/v1/directory/employees") return { items: many, total: 9, limit: 30, offset: 0, data_notice: "" };
        return undefined;
      }),
    );
    expect(await within(dialog).findByRole("option", { name: "2026 annual review" })).toBeInTheDocument();
    expect(within(dialog).queryByRole("option", { name: "Closed review" })).toBeNull();
    await within(dialog).findByRole("button", { name: "Add Pat0 Lee" });
    for (let i = 0; i < 8; i++) await userEvent.click(within(dialog).getByRole("button", { name: `Add Pat${i} Lee` }));
    expect(within(dialog).getByText(/8 chosen/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Add Pat8 Lee" })).toBeDisabled();
    expect(posted(`${BASE}/feedback/requests`)).toHaveLength(0); // adding people never submits the form
  });

  it("says so when no cycle is open for feedback", async () => {
    const dialog = await openDialog(
      stub((url) => (url.pathname === `${BASE}/cycles` ? [cycle({ status: "calibration", open_actions: ["calibrate"] })] : undefined)),
    );
    expect(await within(dialog).findByText(/No review cycle is open for feedback/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Send requests" })).toBeDisabled();
  });

  it("offers a person you manage only to managers", async () => {
    const dialog = await openDialog();
    expect(within(dialog).queryByLabelText("Who is it about?")).toBeNull();
    cleanup();
    page("/?tab=requests", stub(), ["performance:use", "performance:review:team"]);
    await userEvent.click(await screen.findByRole("button", { name: "Ask for 360 feedback" }));
    const again = await screen.findByRole("dialog");
    await userEvent.selectOptions(await within(again).findByLabelText("Who is it about?"), "other");
    expect(within(again).getByLabelText("Person you manage")).toBeInTheDocument();
  });

  it("shows who was asked but never who answered, and hides the count below the minimum", async () => {
    page(
      "/?tab=requests",
      stub((url) =>
        url.pathname === `${BASE}/feedback/requests/sent`
          ? [
              sent(),
              sent({ cycle_id: 2, cycle_name: "2025 annual review", provider_names: ["Iris Vale", "Ravi Shah", "Lena Moss", "Omar Reyes"], requested: 4, answered: 4 }),
            ]
          : undefined,
      ),
    );
    expect(await screen.findByText("Asked: Ravi Shah, Lena Moss, Omar Reyes")).toBeInTheDocument();
    expect(screen.getByText("Results appear once at least 3 people answer")).toBeInTheDocument();
    expect(screen.getByText("4 answered")).toBeInTheDocument();
    // Below the minimum there is no number at all, and no list of answerers anywhere.
    expect(screen.queryByText(/^[0-2] answered$/)).toBeNull();
    expect(screen.queryByText(/answered by/i)).toBeNull();
    expect(screen.getAllByRole("listitem").every((li) => li.classList.contains("enter"))).toBe(true);
  });

  it("explains an empty list", async () => {
    page("/?tab=requests", stub());
    expect(await screen.findByText("No requests yet")).toBeInTheDocument();
  });
});

describe("360 summary", () => {
  it("shows only a count while there are too few answers", async () => {
    page("/?tab=summary", stub((url) => (url.pathname === `${BASE}/feedback/360/3/5` ? summary({ suppressed: true, responses: 2, averages: [], overall_average: null, comments: [] }) : undefined)));
    expect(await screen.findByText("2 of at least 3 answers so far")).toBeInTheDocument();
    expect(screen.queryByText(/of 5/)).toBeNull();
    expect(screen.queryByText("Comments")).toBeNull();
    expect(screen.queryByText("Delivery")).toBeNull();
  });

  it("shows the averages and the comments once there are enough answers, without authors", async () => {
    page("/?tab=summary", stub((url) => (url.pathname === `${BASE}/feedback/360/3/5` ? summary() : undefined)));
    expect(await screen.findByText("4.25 of 5")).toBeInTheDocument();
    expect(screen.getByText("Delivery")).toBeInTheDocument();
    expect(screen.getByText("Ownership")).toBeInTheDocument();
    expect(screen.getByText("3.9 of 5")).toBeInTheDocument();
    const comments = within(screen.getByRole("list", { name: "Comments" })).getAllByRole("listitem");
    expect(comments.map((c) => c.textContent)).toEqual(["Clear plans and steady follow-through.", "Could delegate more."]);
    expect(screen.queryByText(/written by|answered by/i)).toBeNull();
    expect(screen.getByRole("region", { name: "360 summary for Test User" })).toHaveClass("enter");
  });

  it("tells the person their summary appears after release, instead of an error", async () => {
    page("/?tab=summary", stub((url) => (url.pathname === `${BASE}/feedback/360/3/5` ? failure(403, "Not yet.") : undefined)));
    expect(await screen.findByText("Your 360 summary appears after your results are released.")).toBeInTheDocument();
    expect(screen.queryByText(/Your role doesn't include access/)).toBeNull();
  });

  it("says the summary is hidden until feedback closes, instead of an error", async () => {
    const hidden = () =>
      new Response(JSON.stringify({ error: { code: "summary_hidden_until_closed", message: "Hidden until feedback closes." } }), {
        status: 409,
        headers: { "Content-Type": "application/json" },
      });
    page(
      "/?tab=summary",
      stub((url) => (url.pathname === `${BASE}/feedback/360/3/12` ? hidden() : undefined)),
      ["performance:use", "performance:review:team"],
    );
    await userEvent.selectOptions(await screen.findByLabelText("Whose summary"), "other");
    await screen.findByRole("option", { name: "Lena Moss, Engineer" });
    await userEvent.selectOptions(screen.getByLabelText("Person"), "12");
    expect(await screen.findByText("Hidden until feedback closes")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /try again|retry/i })).toBeNull();
  });

  it("lets a manager look up someone else", async () => {
    const { requested } = page(
      "/?tab=summary",
      stub((url) => (url.pathname === `${BASE}/feedback/360/3/12` ? summary({ subject_employee_id: 12, subject_name: "Lena Moss" }) : undefined)),
      ["performance:use", "performance:review:team"],
    );
    await userEvent.selectOptions(await screen.findByLabelText("Whose summary"), "other");
    await screen.findByRole("option", { name: "Lena Moss, Engineer" });
    await userEvent.selectOptions(screen.getByLabelText("Person"), "12");
    expect(await screen.findByRole("region", { name: "360 summary for Lena Moss" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname === `${BASE}/feedback/360/3/12`)).toBe(true);
  });

  it("shows a real error for a manager who may not see a summary", async () => {
    page(
      "/?tab=summary",
      stub((url) => (url.pathname === `${BASE}/feedback/360/3/12` ? failure(403, "No access.") : undefined)),
      ["performance:use", "performance:review:team"],
    );
    await userEvent.selectOptions(await screen.findByLabelText("Whose summary"), "other");
    await screen.findByRole("option", { name: "Lena Moss, Engineer" });
    await userEvent.selectOptions(screen.getByLabelText("Person"), "12");
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});

describe("Notes", () => {
  it("limits a note to 1000 characters and sends the chosen options", async () => {
    page("/?tab=notes", stub((url) => (url.pathname === `${BASE}/feedback/notes` && methodNow() === "POST" ? note(40, "Great demo", { to_employee_id: 11, to_name: "Ravi Shah", kind: "recognition", visibility: "shared" }) : undefined)));
    const text = await screen.findByLabelText("Your note");
    expect(text).toHaveAttribute("maxlength", "1000");
    const send = screen.getByRole("button", { name: "Send note" });
    expect(send).toBeDisabled();
    await userEvent.click(text);
    await userEvent.paste("x".repeat(1200));
    expect((text as HTMLTextAreaElement).value).toHaveLength(1000);
    expect(screen.getByText("1000 of 1000 characters")).toBeInTheDocument();

    fireEvent.change(text, { target: { value: "Great demo" } });
    expect(send).toBeDisabled(); // nobody chosen yet
    await screen.findByRole("option", { name: "Ravi Shah, Engineer" });
    await userEvent.selectOptions(screen.getByLabelText("To"), "11");
    await userEvent.selectOptions(screen.getByLabelText("Kind"), "recognition");
    await userEvent.selectOptions(screen.getByLabelText("Who can see it"), "shared");
    expect(send).toBeEnabled();
    await userEvent.click(send);

    await waitFor(() => expect(posted(`${BASE}/feedback/notes`)).toHaveLength(1));
    expect(posted(`${BASE}/feedback/notes`)[0]).toEqual({ to_employee_id: 11, text: "Great demo", visibility: "shared", kind: "recognition" });
    await waitFor(() => expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).value).toBe("")); // cleared after sending
  });

  it("asks for the box that was chosen", async () => {
    const { requested } = page(
      "/?tab=notes",
      stub((url) =>
        url.pathname === `${BASE}/feedback/notes` && methodNow() === "GET"
          ? { items: [note(1, `Note in ${url.searchParams.get("box")}`)], total: 1, limit: 30, offset: 0 }
          : undefined,
      ),
      ["performance:use", "performance:review:team"],
    );
    expect(await screen.findByText("Note in received")).toBeInTheDocument();
    const boxAsked = () => requested.filter((u) => u.pathname === `${BASE}/feedback/notes`).map((u) => u.searchParams.get("box"));
    for (const [name, box] of [["Sent", "sent"], ["Team", "team"], ["Shared wall", "shared"]] as const) {
      await userEvent.click(screen.getByRole("tab", { name }));
      expect(await screen.findByText(`Note in ${box}`)).toBeInTheDocument();
      expect(boxAsked()).toContain(box);
    }
    const last = requested.filter((u) => u.pathname === `${BASE}/feedback/notes`).at(-1)!;
    expect(last.searchParams.get("limit")).toBe("30");
    expect(last.searchParams.get("offset")).toBe("0");
  });

  it("shows the Team box only with the team permission", async () => {
    page("/?tab=notes", stub());
    await screen.findByRole("tab", { name: "Shared wall" });
    expect(screen.queryByRole("tab", { name: "Team" })).toBeNull();
    cleanup();
    page("/?tab=notes", stub(), ["performance:use", "performance:review:team"]);
    expect(await screen.findByRole("tab", { name: "Team" })).toBeInTheDocument();
  });

  it("labels each note with its kind and who can see it, in words", async () => {
    page(
      "/?tab=notes",
      stub((url) =>
        url.pathname === `${BASE}/feedback/notes` && methodNow() === "GET"
          ? { items: [note(1, "Thanks for the late fix.", { kind: "recognition", visibility: "shared" }), note(2, "Try shorter meetings.")], total: 2, limit: 30, offset: 0 }
          : undefined,
      ),
    );
    const items = await screen.findAllByRole("listitem");
    const first = items.find((li) => li.textContent?.includes("Thanks for the late fix."))!;
    expect(within(first).getByText("Recognition")).toBeInTheDocument();
    expect(within(first).getByText("Shared on the wall")).toBeInTheDocument();
    expect(within(first).getByText("Ravi Shah", { exact: false })).toBeInTheDocument();
    expect(within(first).getByText("20 Nov 2026")).toBeInTheDocument();
    const second = items.find((li) => li.textContent?.includes("Try shorter meetings."))!;
    expect(within(second).getByText("Private")).toBeInTheDocument();
    expect(first).toHaveClass("enter");
  });

  it("pages through a long box and explains an empty or failed one", async () => {
    const { requested } = page(
      "/?tab=notes",
      stub((url) =>
        url.pathname === `${BASE}/feedback/notes` && methodNow() === "GET"
          ? { items: [note(1, `Page at ${url.searchParams.get("offset")}`)], total: 45, limit: 30, offset: Number(url.searchParams.get("offset")) }
          : undefined,
      ),
    );
    expect(await screen.findByText("Page at 0")).toBeInTheDocument();
    expect(screen.getByText("1–30 of 45")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("Page at 30")).toBeInTheDocument();
    expect(requested.some((u) => u.searchParams.get("offset") === "30")).toBe(true);
    cleanup();

    page("/?tab=notes", stub());
    expect(await screen.findByText("No one has written you a note yet.")).toBeInTheDocument();
    cleanup();

    page("/?tab=notes", stub((url) => (url.pathname === `${BASE}/feedback/notes` && methodNow() === "GET" ? failure(500, "Database is busy.") : undefined)));
    expect(await screen.findByText("Database is busy.")).toBeInTheDocument();
  });
});
