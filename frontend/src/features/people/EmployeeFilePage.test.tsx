import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { EmployeeFilePage } from "./EmployeeFilePage";
import { apiError, jsonBody, renderPeople, SELF_ID, type Call } from "./testHarness";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const OTHER = 9;
const HR = ["directory:read", "employee:read:all", "employee:write", "document:manage"];
const HR_ADMIN = [...HR, "employee:terminate"];

const person = {
  id: OTHER, first_name: "Ada", last_name: "Lovelace", job_title: "Software engineer", department_id: 2, department_name: "Engineering",
  work_email: "ada@corvane.example", location: "Istanbul", manager_id: null, status: "active", view: "full", relationship: "other",
  employee_number: "E-0009", hire_date: "2024-03-01", employment_type: "full_time", birth_date: "1990-05-04", phone: "+90 532 555 0101", home_city: "Izmir",
};
const history = [
  { id: 2, effective_date: "2025-06-01", change_type: "promotion", job_title: "Software engineer", department_id: 2, department_name: "Engineering", manager_id: null, manager_name: null, note: "Annual review", termination_type: null },
  { id: 1, effective_date: "2024-03-01", change_type: "hire", job_title: "Junior engineer", department_id: 2, department_name: "Engineering", manager_id: null, manager_name: null, note: null, termination_type: null },
];
const contract = { id: 1, contract_type: "permanent", start_date: "2024-03-01", end_date: null, weekly_hours: "40.0", probation_end: "2024-06-01", status: "active" };
const qualifications = [
  { id: 3, kind: "certificate", title: "Cloud practitioner", issuer: "Skills Board", awarded_on: "2019-01-10", expires_on: "2020-01-10" },
  { id: 4, kind: "degree", title: "BSc Computer Science", issuer: "Bosphorus University", awarded_on: "2012-06-15", expires_on: null },
];
const document = { id: 5, category: "contract", title: "Employment contract", filename: "contract.pdf", content_type: "application/pdf", size_bytes: 52_000, sha256: "x", visibility: "hr_only", uploaded_at: "2024-03-01T09:00:00Z" };

interface Setup {
  file?: Record<string, unknown>;
  permissions?: string[];
  at?: string;
  /** Overrides a section, by the last part of its address ("job-history", "documents", ...). A Response answers with that error. */
  sections?: Record<string, unknown | ((c: Call) => unknown)>;
  /** Answers every write (POST, PATCH, DELETE). */
  write?: (c: Call) => unknown;
}

function open({ file = {}, permissions = HR, at = `/people/${OTHER}`, sections = {}, write }: Setup = {}) {
  const id = (at.match(/\/people\/(\d+)/)?.[1] ?? String(OTHER));
  const defaults: Record<string, unknown> = {
    "job-history": history, contracts: [contract], qualifications, documents: [document],
  };
  return renderPeople(<Route path="/people/:id" element={<EmployeeFilePage />} />, {
    at,
    permissions,
    handler: (c) => {
      const path = c.url.pathname;
      if (c.method !== "GET" && write) return write(c);
      if (path === `/api/v1/hr/employees/${id}`) return { ...person, id: Number(id), ...file };
      const section = path.split("/").at(-1) ?? "";
      if (c.method === "GET" && section in { ...defaults, ...sections }) {
        const v = { ...defaults, ...sections }[section];
        return typeof v === "function" ? (v as (c: Call) => unknown)(c) : v;
      }
      return null;
    },
  });
}

const tabNames = () => screen.getAllByRole("tab").map((t) => t.textContent);
const goTo = (name: string) => userEvent.click(screen.getByRole("tab", { name }));
const has = (name: string | RegExp) => screen.queryByRole("button", { name }) !== null;

describe("employee file: tabs by role", () => {
  it("shows HR every tab and every write button", async () => {
    open({ permissions: HR_ADMIN });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    expect(tabNames()).toEqual(["Profile", "Job", "Contracts", "Qualifications", "Documents"]);
    expect(has("Edit personal details")).toBe(true);
    await goTo("Job");
    expect(await screen.findByRole("button", { name: "Edit job" })).toBeInTheDocument();
    expect(has("Terminate employment")).toBe(true);
    await goTo("Contracts");
    expect(await screen.findByRole("button", { name: "New contract" })).toBeInTheDocument();
    await goTo("Qualifications");
    expect(await screen.findByRole("button", { name: "Add qualification" })).toBeInTheDocument();
    await goTo("Documents");
    expect(await screen.findByRole("button", { name: "Upload document" })).toBeInTheDocument();
  });

  it("offers Terminate only to someone who may terminate", async () => {
    open({ permissions: HR });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Job");
    expect(await screen.findByRole("button", { name: "Edit job" })).toBeInTheDocument();
    expect(has("Terminate employment")).toBe(false);
  });

  it("lets an employee read their own contracts and documents, without edit buttons", async () => {
    open({ at: `/people/${SELF_ID}`, permissions: ["directory:read"], file: { relationship: "self" } });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    expect(tabNames()).toEqual(["Profile", "Job", "Contracts", "Qualifications", "Documents"]);
    await goTo("Contracts");
    expect(await screen.findByText("Permanent")).toBeInTheDocument();
    expect(has("New contract")).toBe(false);
    await goTo("Documents");
    expect(await screen.findByRole("button", { name: "Download Employment contract" })).toBeInTheDocument();
    expect(has("Upload document")).toBe(false);
    expect(has("Edit personal details")).toBe(false);
  });

  it("hides Edit, Terminate and New contract on HR's own file, whatever the permissions", async () => {
    open({ at: `/people/${SELF_ID}`, permissions: HR_ADMIN, file: { relationship: "self" } });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    expect(has("Edit personal details")).toBe(false);
    await goTo("Job");
    await screen.findByText("Note: Annual review");
    expect(has("Edit job")).toBe(false);
    expect(has("Terminate employment")).toBe(false);
    await goTo("Contracts");
    await screen.findByText("Permanent");
    expect(has("New contract")).toBe(false);
    await goTo("Qualifications");
    await screen.findByText("BSc Computer Science");
    expect(has("Add qualification")).toBe(false);
  });

  it("gives a colleague only Profile, Job and Qualifications, even if the address asks for Contracts", async () => {
    open({ permissions: ["directory:read"], file: { view: "basic" }, at: `/people/${OTHER}?tab=contracts` });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    expect(tabNames()).toEqual(["Profile", "Job", "Qualifications"]);
    expect(screen.getByRole("tab", { name: "Profile" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Personal details are visible to this person, their managers and HR.")).toBeInTheDocument();
    expect(screen.queryByText("Date of birth")).toBeNull();
  });

  it("lets a manager read a report's job history but not their contracts", async () => {
    open({ permissions: ["directory:read", "employee:read:team"], file: { relationship: "report", view: "basic" } });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    expect(screen.queryByRole("tab", { name: "Contracts" })).toBeNull();
    await goTo("Job");
    expect(await screen.findByText("Hired")).toBeInTheDocument();
    expect(screen.getByText("Promoted")).toBeInTheDocument();
    expect(has("Edit job")).toBe(false);
  });

  it("opens the tab named in the address", async () => {
    open({ at: `/people/${OTHER}?tab=documents` });
    expect(await screen.findByRole("button", { name: "Download Employment contract" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Documents" })).toHaveAttribute("aria-selected", "true");
  });

  it("explains a bad address instead of calling the server", async () => {
    const { calls } = open({ at: "/people/abc" });
    expect(await screen.findByText("This address is not an employee file")).toBeInTheDocument();
    expect(calls.some((c) => c.url.pathname.startsWith("/api/v1/hr/"))).toBe(false);
  });
});

describe("employee file: failures and empty states", () => {
  it("shows a role explanation inside the tab when the server says 403", async () => {
    open({
      permissions: ["directory:read"],
      file: { view: "basic" },
      sections: { "job-history": apiError(403, "permission_denied", "No.") },
    });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Job");
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
    // The rest of the file is still there.
    expect(screen.getByRole("tab", { name: "Job" })).toBeInTheDocument();
    expect(screen.getByText("Software engineer")).toBeInTheDocument();
  });

  it("says why Documents is empty and what to do", async () => {
    open({ sections: { documents: [] } });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Documents");
    const title = await screen.findByText("No documents on file");
    expect(title.closest(".enter")).not.toBeNull();
    expect(screen.getByText(/Use Upload document/)).toBeInTheDocument();
  });

  it("offers a retry when a tab fails to load", async () => {
    let calls = 0;
    open({ sections: { qualifications: () => (++calls === 1 ? apiError(500, "internal_error", "Boom.") : qualifications) } });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Qualifications");
    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText("BSc Computer Science")).toBeInTheDocument();
  });

  it("marks an expired qualification with text", async () => {
    open();
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Qualifications");
    const row = (await screen.findByText("Cloud practitioner")).closest("tr")!;
    expect(within(row).getByText("Expired")).toBeInTheDocument();
    const other = screen.getByText("BSc Computer Science").closest("tr")!;
    expect(within(other).queryByText("Expired")).toBeNull();
  });
});

describe("employee file: someone who has left", () => {
  const left = { status: "terminated", termination_date: "2026-03-03", termination_reason: "resignation", termination_type: "voluntary" };

  it("tells HR the date and reason and hides every write button except document upload", async () => {
    open({ permissions: HR_ADMIN, file: left });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    expect(screen.getByText("Left the company", { exact: true })).toBeInTheDocument(); // the status pill
    expect(screen.getByText(/Left the company on 3 Mar 2026\. Reason: resignation, voluntary\./)).toBeInTheDocument();
    expect(has("Edit personal details")).toBe(false);
    await goTo("Job");
    await screen.findByText("Note: Annual review");
    expect(has("Edit job")).toBe(false);
    expect(has("Terminate employment")).toBe(false);
    await goTo("Contracts");
    await screen.findByText("Permanent");
    expect(has("New contract")).toBe(false);
    await goTo("Qualifications");
    await screen.findByText("BSc Computer Science");
    expect(has("Add qualification")).toBe(false);
    await goTo("Documents");
    expect(await screen.findByRole("button", { name: "Upload document" })).toBeInTheDocument();
  });

  it("tells everyone else only that the person left", async () => {
    // The server leaves the date and reason out of the answer for anyone but HR.
    open({ permissions: ["directory:read"], file: { status: "terminated", view: "basic" } });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    expect(screen.getByText("Left the company.")).toBeInTheDocument();
    expect(screen.queryByText(/Reason/)).toBeNull();
  });
});

describe("employee file: writes", () => {
  it("terminates with the date, reason and note the form holds", async () => {
    const { writes } = open({ permissions: HR_ADMIN });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Job");
    await userEvent.click(await screen.findByRole("button", { name: "Terminate employment" }));
    const dialog = await screen.findByRole("dialog", { name: "Terminate employment" });
    expect(within(dialog).getByText("This ends the contract and removes the person from search. The record stays.")).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("Last day of employment"), { target: { value: "2026-11-01" } });
    await userEvent.selectOptions(within(dialog).getByLabelText("Reason"), "Resignation");
    await userEvent.type(within(dialog).getByLabelText("Note (optional)"), "Moving abroad");
    await userEvent.click(within(dialog).getByRole("button", { name: "Terminate employment" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    const post = writes()[0]!;
    expect(post.method).toBe("POST");
    expect(post.url.pathname).toBe(`/api/v1/hr/employees/${OTHER}/terminate`);
    expect(jsonBody(post)).toEqual({ termination_date: "2026-11-01", reason: "resignation", note: "Moving abroad" });
  });

  it("does not terminate without a date and a reason", async () => {
    const { writes } = open({ permissions: HR_ADMIN });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Job");
    await userEvent.click(await screen.findByRole("button", { name: "Terminate employment" }));
    const dialog = await screen.findByRole("dialog", { name: "Terminate employment" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Terminate employment" }));
    expect(await within(dialog).findByText("Enter the last day of employment.")).toBeInTheDocument();
    expect(within(dialog).getByText("Choose a reason.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("sends only what changed when editing the job, and marks a promotion", async () => {
    const { writes } = open();
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Job");
    await userEvent.click(await screen.findByRole("button", { name: "Edit job" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit job" });
    const title = within(dialog).getByLabelText("Job title");
    await userEvent.clear(title);
    await userEvent.type(title, "Senior software engineer");
    await userEvent.click(within(dialog).getByLabelText("This is a promotion"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save job" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.method).toBe("PATCH");
    expect(jsonBody(writes()[0]!)).toEqual({ job_title: "Senior software engineer", is_promotion: true });
  });

  it("refuses a promotion that has no new title", async () => {
    const { writes } = open();
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Job");
    await userEvent.click(await screen.findByRole("button", { name: "Edit job" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit job" });
    const place = within(dialog).getByLabelText("Location");
    await userEvent.clear(place);
    await userEvent.type(place, "Ankara");
    await userEvent.click(within(dialog).getByLabelText("This is a promotion"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save job" }));
    expect(await within(dialog).findByText("A promotion needs a new job title.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("uploads a document as multipart form data with its four fields", async () => {
    const { writes } = open();
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Documents");
    await userEvent.click(await screen.findByRole("button", { name: "Upload document" }));
    const dialog = await screen.findByRole("dialog", { name: "Upload document" });
    const file = new File(["%PDF-1.4 demo"], "offer.pdf", { type: "application/pdf" });
    await userEvent.upload(within(dialog).getByLabelText("File"), file);
    await userEvent.selectOptions(within(dialog).getByLabelText("Category"), "Contract");
    const title = within(dialog).getByLabelText("Title");
    expect(title).toHaveValue("offer"); // offered from the file name
    await userEvent.clear(title);
    await userEvent.type(title, "Offer letter");
    await userEvent.selectOptions(within(dialog).getByLabelText("Who can see it"), "HR only");
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    const post = writes()[0]!;
    expect(post.url.pathname).toBe(`/api/v1/hr/employees/${OTHER}/documents`);
    expect(post.body).toBeInstanceOf(FormData);
    const form = post.body as FormData;
    expect((form.get("file") as File).name).toBe("offer.pdf");
    expect(form.get("category")).toBe("contract");
    expect(form.get("title")).toBe("Offer letter");
    expect(form.get("visibility")).toBe("hr_only");
  });

  it("checks the size of a file before sending it, and shows the server's reason when it refuses one", async () => {
    const { writes } = open();
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Documents");
    await userEvent.click(await screen.findByRole("button", { name: "Upload document" }));
    const dialog = await screen.findByRole("dialog", { name: "Upload document" });
    const big = new File([new Uint8Array(2 * 1024 * 1024 + 1)], "big.pdf", { type: "application/pdf" });
    await userEvent.upload(within(dialog).getByLabelText("File"), big);
    await userEvent.selectOptions(within(dialog).getByLabelText("Category"), "Other");
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    expect(await within(dialog).findByText("That file is larger than 2 MB.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("shows the server's message when it rejects the file content", async () => {
    const { writes } = open({ write: () => apiError(422, "file_type", "Only PDF, PNG and JPEG files are accepted.", "file") });
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Documents");
    await userEvent.click(await screen.findByRole("button", { name: "Upload document" }));
    const dialog = await screen.findByRole("dialog", { name: "Upload document" });
    await userEvent.upload(within(dialog).getByLabelText("File"), new File(["not really a pdf"], "fake.pdf", { type: "application/pdf" }));
    await userEvent.selectOptions(within(dialog).getByLabelText("Category"), "Other");
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    expect(await within(dialog).findByText("Only PDF, PNG and JPEG files are accepted.")).toBeInTheDocument();
    expect(writes()).toHaveLength(1);
    // The dialog stays open so the person can pick another file.
    expect(screen.getByRole("dialog", { name: "Upload document" })).toBeInTheDocument();
  });

  it("asks before removing a qualification, then deletes the one that was chosen", async () => {
    const { writes } = open();
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Qualifications");
    await userEvent.click(await screen.findByRole("button", { name: "Remove Cloud practitioner" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove this qualification?" });
    expect(writes()).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.method).toBe("DELETE");
    expect(writes()[0]!.url.pathname).toBe(`/api/v1/hr/employees/${OTHER}/qualifications/3`);
  });

  it("asks before deleting a document", async () => {
    const { writes } = open();
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Documents");
    await userEvent.click(await screen.findByRole("button", { name: "Delete Employment contract" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete this document?" });
    expect(writes()).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.url.pathname).toBe(`/api/v1/hr/employees/${OTHER}/documents/5`);
  });

  it("shows who can see a document to HR, and nothing about visibility to the employee", async () => {
    open();
    await screen.findByRole("heading", { level: 1, name: "Ada Lovelace" });
    await goTo("Documents");
    expect((await screen.findAllByText("HR only")).length).toBeGreaterThan(0);
    cleanup();
    vi.unstubAllGlobals();
    open({ at: `/people/${SELF_ID}?tab=documents`, permissions: ["directory:read"], file: { relationship: "self" }, sections: { documents: [{ ...document, visibility: "employee" }] } });
    await screen.findByText("Employment contract");
    expect(screen.queryByText("HR only")).toBeNull();
    expect(screen.queryByText("Employee can see")).toBeNull();
  });
});
