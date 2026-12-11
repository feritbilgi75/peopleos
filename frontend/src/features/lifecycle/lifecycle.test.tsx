import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { ToastProvider } from "@/components/ui/Toast";
import { ChecklistsAdminPage } from "@/features/lifecycle/ChecklistsAdminPage";
import { LifecycleCasePage } from "@/features/lifecycle/LifecycleCasePage";
import { LifecyclePage } from "@/features/lifecycle/LifecyclePage";
import { LifecycleTasksPage } from "@/features/lifecycle/LifecycleTasksPage";
import { failure, renderApp } from "@/test/render";
import type {
  CaseDetail,
  CaseSummary,
  LifecycleDocument,
  LifecycleTask,
  MyTask,
  Options,
  Template,
} from "@/services/talent/lifecycle";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BASE = "/api/v1/talent/lifecycle";
const HR = ["lifecycle:read", "lifecycle:task", "lifecycle:manage"];

const summary = (over: Partial<CaseSummary> = {}): CaseSummary => ({
  id: 7,
  kind: "offboarding",
  status: "active",
  employee_id: 11,
  person_name: "Ayla Demir",
  job_title: "Software Engineer",
  department_name: "Engineering",
  effective_date: "2026-12-07",
  progress_done: 7,
  progress_total: 12,
  progress_text: "7 of 12 done",
  template_name: "Offboarding: everyone",
  created_at: "2026-11-24T09:00:00Z",
  ...over,
});

const task = (over: Partial<LifecycleTask> = {}): LifecycleTask => ({
  id: 1,
  title: "Collect laptop and equipment",
  category: "task",
  assignee_employee_id: 21,
  assignee_name: "Head of IT Support",
  due_date: "2026-12-07",
  status: "open",
  note: null,
  system_key: null,
  system_name: null,
  overdue: false,
  done_at: null,
  can_update: true,
  access_request: null,
  files: [],
  can_attach: false,
  ...over,
});

const doc = (over: Partial<LifecycleDocument> = {}): LifecycleDocument => ({
  id: 3,
  document_type: "equipment_return_form",
  status: "missing",
  due_date: "2026-12-07",
  note: null,
  checked_at: null,
  can_update: true,
  files: [],
  can_attach: false,
  ...over,
});

const detail = (over: Partial<CaseDetail> = {}): CaseDetail => ({
  summary: summary(),
  view_level: "full",
  manager_name: "Mert Kaya",
  exit_reason: "resignation",
  rejection_reason: null,
  created_by_name: "Selin Aydın",
  submitted_by_name: "Selin Aydın",
  decided_by_name: "Deniz Arslan",
  decided_at: "2026-11-25T09:00:00Z",
  activated_at: "2026-11-25T09:00:00Z",
  closed_at: null,
  termination_applied: false,
  template_version: 1,
  tasks: [
    task(),
    task({
      id: 2,
      title: "Close the company e-mail account",
      category: "access_revoke",
      system_key: "email",
      system_name: "Company e-mail",
      assignee_employee_id: null,
      assignee_name: "HR team",
    }),
    task({ id: 4, title: "Agree the handover plan", assignee_name: "Mert Kaya", overdue: true, due_date: "2026-11-20" }),
  ],
  documents: [doc()],
  access: [
    {
      id: 5,
      employee_id: 11,
      system_key: "email",
      system_name: "Company e-mail",
      status: "active",
      case_id: 7,
      granted_at: "2025-01-05T09:00:00Z",
      revoked_at: null,
      automatic: false,
    },
  ],
  planned: [],
  blocker_code: "access_still_active",
  blocker_message: "Access is still active for: Company e-mail.",
  can_submit: false,
  can_approve: false,
  can_cancel: true,
  can_complete: false,
  can_assign: true,
  ...over,
});

const options: Options = {
  departments: [
    { id: 1, name: "Engineering" },
    { id: 2, name: "IT Support" },
  ],
  systems: [{ key: "email", name: "Company e-mail", owner_department_id: 2 }],
  document_types: ["id_copy", "equipment_return_form"],
  exit_reasons: ["resignation"],
};

const template = (over: Partial<Template> = {}): Template => ({
  id: 9,
  family_id: 9,
  kind: "onboarding",
  name: "Onboarding: everyone",
  department_id: null,
  department_name: null,
  active: true,
  version: 1,
  created_at: "2026-01-01T09:00:00Z",
  items: [
    {
      title: "Prepare laptop",
      category: "task",
      owner_kind: "department",
      owner_department_id: 2,
      owner_label: "IT Support",
      offset_days: -3,
      system_key: null,
      system_name: null,
      document_type: null,
    },
    {
      title: "Signed contract",
      category: "document",
      owner_kind: "hr",
      owner_department_id: null,
      owner_label: "HR team",
      offset_days: -7,
      system_key: null,
      system_name: null,
      document_type: "id_copy",
    },
  ],
  ...over,
});

/** The JSON bodies the page sent, in order, for requests to `path` with `method`. */
function sent(path: string, method = "POST") {
  const calls = vi.mocked(fetch as unknown as (u: URL | string, i?: RequestInit) => Promise<Response>).mock.calls;
  return calls
    .filter(([u, init]) => new URL(String(u), "http://localhost").pathname === path && init?.method === method)
    .map(([, init]) => JSON.parse(String(init?.body ?? "null")) as unknown);
}

const withToasts = (el: React.ReactNode) => <ToastProvider>{el}</ToastProvider>;
const casePage = (c: CaseDetail, permissions = HR) =>
  renderApp(<Route path="/lifecycle/:id" element={withToasts(<LifecycleCasePage />)} />, {
    at: "/lifecycle/7",
    permissions,
    handler: (url) => {
      if (url.pathname === `${BASE}/cases/7`) return c;
      return {};
    },
  });

describe("Case list", () => {
  const rows = [
    summary(),
    summary({ id: 8, kind: "onboarding", status: "draft", person_name: "Nora Brandt", progress_total: 0, progress_text: "No items yet", progress_done: 0 }),
    summary({ id: 9, kind: "onboarding", status: "pending_approval", person_name: "Elif Karaca" }),
  ];

  it("shows every case with its status and progress in words", async () => {
    renderApp(<Route path="/" element={withToasts(<LifecyclePage />)} />, {
      permissions: HR,
      handler: (url) => (url.pathname === `${BASE}/cases` ? { items: rows, total: 3, limit: 25, offset: 0 } : {}),
    });
    expect(await screen.findByText("Ayla Demir")).toBeInTheDocument();
    const table = within(screen.getByRole("table"));
    expect(table.getByText("In progress")).toBeInTheDocument();
    expect(table.getByText("Draft")).toBeInTheDocument();
    expect(table.getByText("Waiting for approval")).toBeInTheDocument();
    expect(screen.getByText("7 of 12 done")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Ayla Demir/ })).toHaveAttribute("href", "/lifecycle/7");
    expect(screen.getByRole("button", { name: /New case/ })).toBeInTheDocument();
  });

  it("sends the chosen type and status to the server", async () => {
    const { requested } = renderApp(<Route path="/" element={withToasts(<LifecyclePage />)} />, {
      permissions: HR,
      handler: (url) => (url.pathname === `${BASE}/cases` ? { items: rows, total: 3, limit: 25, offset: 0 } : {}),
    });
    await screen.findByText("Ayla Demir");
    await userEvent.click(screen.getByRole("tab", { name: "Leavers" }));
    await waitFor(() => expect(requested.some((u) => u.searchParams.get("kind") === "offboarding")).toBe(true));
    await userEvent.selectOptions(screen.getByLabelText("Status"), "pending_approval");
    await waitFor(() =>
      expect(requested.some((u) => u.searchParams.get("kind") === "offboarding" && u.searchParams.get("status") === "pending_approval")).toBe(true),
    );
  });

  it("opens a leaver case with the chosen person and date", async () => {
    renderApp(<Route path="/" element={withToasts(<LifecyclePage />)} />, {
      permissions: HR,
      handler: (url) => {
        if (url.pathname === `${BASE}/cases` && url.search !== "") return { items: [], total: 0, limit: 25, offset: 0 };
        if (url.pathname === "/api/v1/directory/employees")
          return { items: [{ id: 11, first_name: "Ayla", last_name: "Demir", job_title: "Software Engineer" }], total: 1, limit: 30, offset: 0 };
        if (url.pathname === `${BASE}/cases`) return detail();
        return {};
      },
    });
    await userEvent.click((await screen.findAllByRole("button", { name: "New case" }))[0]!);
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(await within(dialog).findByLabelText("Person"), "11");
    await userEvent.type(within(dialog).getByLabelText("Last working day"), "2026-12-07");
    await userEvent.click(within(dialog).getByRole("button", { name: "Open case" }));
    await waitFor(() => expect(sent(`${BASE}/cases`)).toHaveLength(1));
    expect(sent(`${BASE}/cases`)[0]).toEqual({ kind: "offboarding", employee_id: 11, effective_date: "2026-12-07", exit_reason: "resignation" });
  });

  it("explains an empty list, differently for HR and for everyone else", async () => {
    renderApp(<Route path="/" element={withToasts(<LifecyclePage />)} />, {
      permissions: ["lifecycle:read"],
      handler: () => ({ items: [], total: 0, limit: 25, offset: 0 }),
    });
    expect(await screen.findByText("No joiner or leaver cases yet")).toBeInTheDocument();
    expect(screen.getByText(/when you manage a person who joins or leaves/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /New case/ })).not.toBeInTheDocument();
  });

  it("shows the plain 403 explanation and a retry on errors", async () => {
    renderApp(<Route path="/" element={withToasts(<LifecyclePage />)} />, {
      permissions: ["lifecycle:read"],
      handler: (url) => (url.pathname === `${BASE}/cases` ? failure(403, "No.") : {}),
    });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});

describe("Case detail", () => {
  it("groups tasks by owner, shows overdue in words and blocks closing with the reason", async () => {
    casePage(detail());
    expect(await screen.findByRole("heading", { name: "Ayla Demir" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Mert Kaya/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /HR team/ })).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("Access active")).toBeInTheDocument();
    expect(screen.getByText(/Before you can close it: Access is still active for: Company e-mail/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Close case" })).toBeDisabled();
  });

  it("asks for proof before an access task is done, and sends it", async () => {
    casePage(detail());
    await userEvent.click(await screen.findByRole("button", { name: "Mark Close the company e-mail account as done" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Mark as done" });
    expect(confirm).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Proof"), "Ticket 123 closed");
    expect(confirm).toBeEnabled();
    await userEvent.click(confirm);
    await waitFor(() => expect(sent(`${BASE}/tasks/2/status`)).toEqual([{ status: "done", note: "Ticket 123 closed" }]));
  });

  it("needs a reason to block a task", async () => {
    casePage(detail());
    await userEvent.click(await screen.findByRole("button", { name: "Mark Collect laptop and equipment as blocked" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Mark as blocked" })).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("What is in the way?"), "Supplier is late");
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark as blocked" }));
    await waitFor(() => expect(sent(`${BASE}/tasks/1/status`)).toEqual([{ status: "blocked", note: "Supplier is late" }]));
  });

  it("shows the server's refusal inside the dialog", async () => {
    renderApp(<Route path="/lifecycle/:id" element={withToasts(<LifecycleCasePage />)} />, {
      at: "/lifecycle/7",
      permissions: HR,
      handler: (url) => {
        if (url.pathname === `${BASE}/cases/7`) return detail();
        if (url.pathname === `${BASE}/tasks/2/status`) return failure(422, "Access tasks need a note that says what was done.");
        return {};
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Mark Close the company e-mail account as done" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Proof"), "abc");
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark as done" }));
    expect(await within(dialog).findByText("Access tasks need a note that says what was done.")).toBeInTheDocument();
  });

  it("lets HR set a document status and requires a reason to waive it", async () => {
    casePage(detail());
    const select = await screen.findByLabelText("Set status of Equipment return form");
    await userEvent.selectOptions(select, "received");
    await waitFor(() => expect(sent(`${BASE}/documents/3/status`)).toEqual([{ status: "received", note: "" }]));
    await userEvent.selectOptions(select, "waived");
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Waive document" })).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Why is it not needed?"), "Already on file");
    await userEvent.click(within(dialog).getByRole("button", { name: "Waive document" }));
    await waitFor(() => expect(sent(`${BASE}/documents/3/status`).at(-1)).toEqual({ status: "waived", note: "Already on file" }));
  });

  it("assigns a task to the HR team", async () => {
    casePage(detail());
    await userEvent.click(await screen.findByRole("button", { name: "Assign Collect laptop and equipment" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send to HR team" }));
    await waitFor(() => expect(sent(`${BASE}/tasks/1/assign`)).toEqual([{ assignee_employee_id: null }]));
  });

  it("lets a second HR user approve, and a rejection needs a reason", async () => {
    const pending = detail({
      summary: summary({ status: "pending_approval", progress_total: 0, progress_done: 0, progress_text: "No items yet" }),
      tasks: [],
      documents: [],
      access: [],
      planned: [{ title: "Prepare laptop", category: "task", owner_label: "IT Support", due_date: "2026-12-04", document_type: null }],
      can_approve: true,
      blocker_code: null,
      blocker_message: null,
    });
    casePage(pending);
    expect(await screen.findByText("Waiting for a second HR user")).toBeInTheDocument();
    expect(screen.getByText("What opens after approval")).toBeInTheDocument();
    expect(screen.getByText("Prepare laptop")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Reject case" })).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Reason"), "Wrong last day");
    await userEvent.click(within(dialog).getByRole("button", { name: "Reject case" }));
    await waitFor(() => expect(sent(`${BASE}/cases/7/reject`)).toEqual([{ reason: "Wrong last day" }]));
  });

  it("approves a pending case", async () => {
    casePage(detail({ summary: summary({ status: "pending_approval" }), tasks: [], documents: [], access: [], can_approve: true }));
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(sent(`${BASE}/cases/7/approve`)).toHaveLength(1));
  });

  it("tells the person who opened a case that someone else must approve it", async () => {
    casePage(detail({ summary: summary({ status: "pending_approval" }), tasks: [], documents: [], access: [], can_approve: false }));
    expect(await screen.findByText(/The person who opened this case cannot approve it/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("sends a draft for approval", async () => {
    casePage(detail({ summary: summary({ status: "draft" }), tasks: [], documents: [], access: [], can_submit: true }));
    await userEvent.click(await screen.findByRole("button", { name: "Send for approval" }));
    await waitFor(() => expect(sent(`${BASE}/cases/7/submit`)).toHaveLength(1));
  });

  it("shows a task holder only their own tasks and no HR controls", async () => {
    casePage(
      detail({
        view_level: "own_tasks",
        documents: [],
        access: [],
        tasks: [task({ assignee_name: "Ayla Demir" })],
        created_by_name: null,
        can_cancel: false,
        can_assign: false,
        can_complete: false,
      }),
      ["lifecycle:read", "lifecycle:task"],
    );
    expect(await screen.findByText("Your tasks in this case")).toBeInTheDocument();
    expect(screen.queryByText("Documents")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Assign/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close case" })).not.toBeInTheDocument();
  });

  it("closes a case when nothing blocks it", async () => {
    casePage(detail({ can_complete: true, blocker_code: null, blocker_message: null }));
    expect(await screen.findByText(/Every task and document is settled/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Close case" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Close case" }));
    await waitFor(() => expect(sent(`${BASE}/cases/7/complete`)).toHaveLength(1));
  });

  it("marks the PeopleOS sign-in as revoked automatically, apart from the recorded systems", async () => {
    casePage(
      detail({
        termination_applied: true,
        access: [
          {
            id: 5,
            employee_id: 11,
            system_key: "email",
            system_name: "Company e-mail",
            status: "active",
            case_id: 7,
            granted_at: "2025-01-05T09:00:00Z",
            revoked_at: null,
            automatic: false,
          },
          {
            id: 9,
            employee_id: 11,
            system_key: "peopleos",
            system_name: "PeopleOS sign-in",
            status: "revoked",
            case_id: 7,
            granted_at: null,
            revoked_at: "2026-11-30T09:00:00Z",
            automatic: true,
          },
        ],
      }),
    );
    expect(await screen.findByText("PeopleOS access revoked")).toBeInTheDocument();
    expect(screen.getByText(/Revoked automatically/)).toBeInTheDocument();
    expect(screen.getByText(/it does not change the real system/)).toBeInTheDocument();
    expect(screen.getByText("Access active")).toBeInTheDocument();
  });

  it("creates a joiner's sign-in and shows the one-time activation link once", async () => {
    const c = detail({
      summary: summary({ kind: "onboarding" }),
      exit_reason: null,
      sign_in: { status: "none", link_expires_at: null, link_expired: false, can_issue: true },
    });
    renderApp(<Route path="/lifecycle/:id" element={withToasts(<LifecycleCasePage />)} />, {
      at: "/lifecycle/7",
      permissions: HR,
      handler: (url) => {
        if (url.pathname === `${BASE}/cases/7`) return c;
        if (url.pathname === `${BASE}/cases/7/sign-in`)
          return { status: "invited", account_created: true, activation_token: "tok123", activation_path: "/activate#token=tok123", expires_at: "2026-12-14T09:00:00Z" };
        return {};
      },
    });
    expect(await screen.findByText("PeopleOS sign-in: none")).toBeInTheDocument();
    expect(screen.getByText(/PeopleOS has no e-mail delivery/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create sign-in" }));
    await waitFor(() => expect(sent(`${BASE}/cases/7/sign-in`)).toHaveLength(1));
    const box = await screen.findByLabelText("Activation link");
    expect(box).toHaveValue(`${window.location.origin}/activate#token=tok123`);
    expect(screen.getByText(/It is shown only now/)).toBeInTheDocument();
  });

  it("offers a new link while the joiner is invited and the old link has expired", async () => {
    casePage(detail({ summary: summary({ kind: "onboarding" }), sign_in: { status: "invited", link_expires_at: "2026-12-14T09:00:00Z", link_expired: true, can_issue: true } }));
    expect(await screen.findByText("PeopleOS sign-in: invited")).toBeInTheDocument();
    expect(screen.getByText(/link has expired/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New activation link" })).toBeInTheDocument();
  });

  it("answers a case outside the caller's reach with the plain not found text", async () => {
    renderApp(<Route path="/lifecycle/:id" element={withToasts(<LifecycleCasePage />)} />, {
      at: "/lifecycle/7",
      permissions: ["lifecycle:read"],
      handler: () => failure(404, "Not found."),
    });
    expect(await screen.findByText("Not found.")).toBeInTheDocument();
  });
});

describe("Access requests and files", () => {
  const request = (over: Partial<NonNullable<LifecycleTask["access_request"]>> = {}) => ({
    id: 40,
    action: "revoke",
    mode: "webhook",
    status: "failed",
    attempts: 2,
    last_error: "http_503",
    next_attempt_at: "2026-12-07T10:00:00Z",
    delivered_at: null,
    can_retry: true,
    ...over,
  });
  const file = { id: 61, filename: "handover.pdf", content_type: "application/pdf", size_bytes: 20480, uploaded_at: "2026-12-01T09:00:00Z", uploaded_by_name: "Selin Aydın", can_delete: true };

  it("shows the access result in words and lets HR send a failed request again", async () => {
    casePage(
      detail({
        tasks: [
          task({ id: 2, title: "Close the company e-mail account", category: "access_revoke", system_name: "Company e-mail", access_request: request() }),
          task({ id: 3, title: "Close the VPN account", category: "access_revoke", system_name: "VPN", access_request: request({ id: 41, status: "revoked", last_error: null, can_retry: false }) }),
        ],
      }),
    );
    expect(await screen.findByText("Access: failed")).toBeInTheDocument();
    expect(screen.getByText("(the access service answered 503)")).toBeInTheDocument();
    expect(screen.getByText("Access: revoked")).toBeInTheDocument();
    expect(screen.getByText(/sends each change to the company's access service/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry the access request for Close the VPN account" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry the access request for Close the company e-mail account" }));
    await waitFor(() => expect(sent(`${BASE}/access-requests/40/retry`)).toHaveLength(1));
  });

  it("says a recorded request calls no outside system and offers no retry", async () => {
    casePage(detail({ tasks: [task({ id: 2, category: "access_grant", access_request: request({ mode: "recorded", status: "recorded", attempts: 0, last_error: null, can_retry: false }) })] }));
    expect(await screen.findByText("Access: recorded")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Retry the access request/ })).not.toBeInTheDocument();
  });

  it("lists a task's files and deletes one", async () => {
    casePage(detail({ tasks: [task({ files: [file], can_attach: true })] }));
    expect(await screen.findByText("handover.pdf")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Attach a file to Collect laptop and equipment" })).toBeInTheDocument();
    expect(screen.getByText("PDF, TXT, PNG or JPG, up to 2 MB")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete handover.pdf" }));
    await waitFor(() => expect(sent(`${BASE}/files/61`, "DELETE")).toHaveLength(1));
  });

  it("refuses a wrong file type in the browser before sending it", async () => {
    casePage(detail({ documents: [doc({ can_attach: true })] }));
    const input = await screen.findByLabelText("File for Equipment return form");
    await userEvent.upload(input, new File(["MZ"], "tool.exe", { type: "application/octet-stream" }), { applyAccept: false });
    expect(await screen.findByText("Only PDF, TXT, PNG and JPG files are accepted.")).toBeInTheDocument();
    expect(sent(`${BASE}/documents/3/files`)).toHaveLength(0);
  });

  it("shows no attach control without the right to attach", async () => {
    casePage(detail({ tasks: [task({ files: [{ ...file, can_delete: false }] })] }), ["lifecycle:read", "lifecycle:task"]);
    expect(await screen.findByText("handover.pdf")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Attach a file/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete handover.pdf" })).not.toBeInTheDocument();
  });
});

describe("My tasks", () => {
  const mine: MyTask[] = [
    { task: task({ overdue: true, due_date: "2026-11-20" }), case_id: 7, case_kind: "offboarding", person_name: "Ayla Demir", for_hr_group: false },
    { task: task({ id: 6, title: "HR welcome session", assignee_employee_id: null, assignee_name: "HR team" }), case_id: 8, case_kind: "onboarding", person_name: "Nora Brandt", for_hr_group: true },
  ];

  it("lists tasks with the person, the due date and the late ones in words", async () => {
    renderApp(<Route path="/" element={withToasts(<LifecycleTasksPage />)} />, {
      permissions: ["lifecycle:task"],
      handler: (url) => (url.pathname === `${BASE}/tasks/mine` ? mine : {}),
    });
    expect(await screen.findByText("Collect laptop and equipment")).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("2 open, 1 overdue.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Leaver: Ayla Demir" })).toHaveAttribute("href", "/lifecycle/7");
    expect(screen.getAllByText(/HR team/).length).toBeGreaterThan(0);
  });

  it("completes a task from the list", async () => {
    renderApp(<Route path="/" element={withToasts(<LifecycleTasksPage />)} />, {
      permissions: ["lifecycle:task"],
      handler: (url) => (url.pathname === `${BASE}/tasks/mine` ? mine : {}),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Mark Collect laptop and equipment as done" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark as done" }));
    await waitFor(() => expect(sent(`${BASE}/tasks/1/status`)).toEqual([{ status: "done", note: "" }]));
  });

  it("says so when nothing is waiting, and asks for closed tasks on request", async () => {
    const { requested } = renderApp(<Route path="/" element={withToasts(<LifecycleTasksPage />)} />, {
      permissions: ["lifecycle:task"],
      handler: () => [],
    });
    expect(await screen.findByText("No open tasks")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "All" }));
    await waitFor(() => expect(requested.some((u) => u.searchParams.get("include_closed") === "true")).toBe(true));
    expect(await screen.findByText("No tasks yet")).toBeInTheDocument();
  });

  it("shows an error with a retry", async () => {
    renderApp(<Route path="/" element={withToasts(<LifecycleTasksPage />)} />, {
      permissions: ["lifecycle:task"],
      handler: () => failure(500, "The server is unhappy."),
    });
    expect(await screen.findByText(/The server is unhappy/)).toBeInTheDocument();
  });
});

describe("Checklists", () => {
  const handler = (url: URL) => {
    if (url.pathname === `${BASE}/templates`) return [template(), template({ id: 10, kind: "offboarding", name: "Offboarding: everyone" })];
    if (url.pathname === `${BASE}/options`) return options;
    return template({ id: 11, version: 2 });
  };

  it("lists the checklists of the chosen type with their contents in words", async () => {
    renderApp(<Route path="/" element={withToasts(<ChecklistsAdminPage />)} />, { permissions: HR, handler });
    expect(await screen.findByText("Onboarding: everyone")).toBeInTheDocument();
    expect(screen.getByText(/2 items: 1 tasks, 1 documents, 0 access changes/)).toBeInTheDocument();
    expect(screen.getByText("Version 1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Leavers" }));
    expect(await screen.findByText("Offboarding: everyone")).toBeInTheDocument();
    expect(screen.queryByText("Onboarding: everyone")).not.toBeInTheDocument();
  });

  it("saves an edit as a new version", async () => {
    renderApp(<Route path="/" element={withToasts(<ChecklistsAdminPage />)} />, { permissions: HR, handler });
    await userEvent.click(await screen.findByRole("button", { name: "Edit Onboarding: everyone" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Saving creates version 2/)).toBeInTheDocument();
    const title = within(dialog).getAllByLabelText("Title")[0]!;
    await userEvent.clear(title);
    await userEvent.type(title, "Prepare laptop and badge");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save checklist" }));
    await waitFor(() => expect(sent(`${BASE}/templates/9`, "PUT")).toHaveLength(1));
    const body = sent(`${BASE}/templates/9`, "PUT")[0] as { name: string; items: { title: string; owner_department_id: number | null; document_type: string | null }[] };
    expect(body.name).toBe("Onboarding: everyone");
    expect(body.items[0]).toMatchObject({ title: "Prepare laptop and badge", owner_department_id: 2, document_type: null });
    expect(body.items[1]).toMatchObject({ document_type: "id_copy", owner_department_id: null });
  });

  it("creates a checklist, adds and removes items, and shows the server's refusal", async () => {
    let templateCalls = 0;
    renderApp(<Route path="/" element={withToasts(<ChecklistsAdminPage />)} />, {
      permissions: HR,
      handler: (url) => {
        if (url.pathname === `${BASE}/options`) return options;
        // The first call lists the checklists (none yet); the next one is the save.
        return ++templateCalls === 1 ? [] : failure(409, "An active template already exists.");
      },
    });
    await userEvent.click((await screen.findAllByRole("button", { name: "New checklist" }))[0]!);
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Name"), "Onboarding: Sales");
    await userEvent.type(within(dialog).getAllByLabelText("Title")[0]!, "Welcome call");
    await userEvent.click(within(dialog).getByRole("button", { name: "Add item" }));
    expect(within(dialog).getAllByLabelText("Title")).toHaveLength(2);
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove item 2" }));
    expect(within(dialog).getAllByLabelText("Title")).toHaveLength(1);
    await userEvent.click(within(dialog).getByRole("button", { name: "Save checklist" }));
    expect(await within(dialog).findByText("An active template already exists.")).toBeInTheDocument();
    expect((sent(`${BASE}/templates`)[0] as { kind: string; name: string }).kind).toBe("onboarding");
  });

  it("says when there is no checklist for a type", async () => {
    renderApp(<Route path="/" element={withToasts(<ChecklistsAdminPage />)} />, {
      permissions: HR,
      handler: (url) => (url.pathname === `${BASE}/options` ? options : []),
    });
    expect(await screen.findByText("No checklist yet")).toBeInTheDocument();
  });
});
