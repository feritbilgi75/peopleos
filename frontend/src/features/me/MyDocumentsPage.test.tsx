import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { MyDocumentsPage } from "./MyDocumentsPage";
import { fileProblem } from "./UploadDialog";
import { apiError, renderMe, type Call } from "./testHarness";
import { doc, me } from "./testData";
import type { EssDocument } from "@/services/hr/ess";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(docs: EssDocument[], extra?: (c: Call) => unknown, alerts = me().alerts) {
  return renderMe(<Route path="/" element={<MyDocumentsPage />} />, {
    handler: (c) => {
      const p = c.url.pathname;
      if (p === "/api/v1/hr/me") return me({ alerts });
      if (p === "/api/v1/hr/me/documents" && c.method === "GET") return docs;
      return extra?.(c) ?? null;
    },
  });
}

const pdf = (name = "first-aid.pdf", size = 1200) => new File([new Uint8Array(size)], name, { type: "application/pdf" });

describe("MyDocumentsPage", () => {
  it("lists documents with download for all and delete only for the ones you added", async () => {
    open([doc(1), doc(2, { title: "Signed contract", category: "contract", uploaded_by_me: false, can_delete: false })]);
    expect(await screen.findByText("Document 1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download Document 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete Document 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download Signed contract" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete Signed contract" })).not.toBeInTheDocument();
    expect(screen.getByText(/by HR/)).toBeInTheDocument();
    expect(screen.getByText("Contract")).toBeInTheDocument();
  });

  it("shows an empty state with a way to add the first document", async () => {
    open([]);
    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload your first document" })).toBeInTheDocument();
  });

  it("shows loading and error states", async () => {
    renderMe(<Route path="/" element={<MyDocumentsPage />} />, { handler: () => new Promise(() => {}) });
    expect(screen.getByLabelText("Loading your documents")).toHaveAttribute("aria-busy", "true");
    cleanup();
    renderMe(<Route path="/" element={<MyDocumentsPage />} />, {
      handler: (c) => (c.url.pathname === "/api/v1/hr/me/documents" ? apiError(500, "internal_error", "An unexpected error occurred.") : me()),
    });
    expect(await screen.findByText("This didn't load")).toBeInTheDocument();
  });

  it("warns about certificates that expire, above the list", async () => {
    open([doc(1)], undefined, [
      { kind: "qualification_expiring", severity: "warning", subject: "Forklift licence", due_date: "2026-12-14", days_left: 20, path: "/me/documents" },
      { kind: "bank_change_pending", severity: "info", subject: "Bank account change", due_date: null, days_left: null, path: "/me/profile" },
    ]);
    const section = (await screen.findByRole("heading", { name: "Certificates that need attention" })).closest("section")!;
    expect(within(section).getByText(/Forklift licence expires on 14 Dec 2026 \(in 20 days\)/)).toBeInTheDocument();
    expect(within(section).queryByText(/bank account/i)).not.toBeInTheDocument();
  });

  it("uploads as multipart with the category and title, never a visibility or an employee id", async () => {
    const { writes } = open([], (c) => (c.method === "POST" ? doc(9) : null));
    await userEvent.click(await screen.findByRole("button", { name: "Upload a document" }));
    const dialog = await screen.findByRole("dialog", { name: "Upload a document" });
    await userEvent.upload(within(dialog).getByLabelText("File"), pdf());
    expect(within(dialog).getByLabelText("Title")).toHaveValue("first-aid");
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    const body = writes()[0]!.body as FormData;
    expect(writes()[0]!.url.pathname).toBe("/api/v1/hr/me/documents");
    expect(body).toBeInstanceOf(FormData);
    expect(body.get("category")).toBe("certificate");
    expect(body.get("title")).toBe("first-aid");
    expect((body.get("file") as File).name).toBe("first-aid.pdf");
    expect([...body.keys()].sort()).toEqual(["category", "file", "title"]);
    expect(await screen.findByText("Document added")).toBeInTheDocument();
  });

  it("offers only the two categories an employee may use", async () => {
    open([]);
    await userEvent.click(await screen.findByRole("button", { name: "Upload a document" }));
    const dialog = await screen.findByRole("dialog");
    const options = within(within(dialog).getByLabelText("Kind of document")).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["Certificate", "Other document"]);
  });

  it("refuses a wrong file in the browser, and shows the server's file error under the file field", async () => {
    const { writes } = open([], () => apiError(422, "file_type", "Only PDF, PNG and JPEG files are accepted.", "file"));
    await userEvent.click(await screen.findByRole("button", { name: "Upload a document" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    expect(await within(dialog).findByText("Choose a file to upload.")).toBeInTheDocument();
    // The picker's accept filter would hide the text file, so switch it off to see our own check.
    await userEvent.setup({ applyAccept: false }).upload(within(dialog).getByLabelText("File"), new File(["x"], "notes.txt"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    expect(await within(dialog).findByText("Only PDF, PNG and JPEG files are accepted.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
    await userEvent.upload(within(dialog).getByLabelText("File"), pdf());
    await userEvent.type(within(dialog).getByLabelText("Title"), "x");
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(await within(dialog).findByText("Only PDF, PNG and JPEG files are accepted.")).toBeInTheDocument();
  });

  it("asks before deleting, then deletes the one file", async () => {
    const { writes } = open([doc(1), doc(2)], (c) => (c.method === "DELETE" ? null : null));
    await userEvent.click(await screen.findByRole("button", { name: "Delete Document 2" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete this document?" });
    expect(writes()).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete document" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.method).toBe("DELETE");
    expect(writes()[0]!.url.pathname).toBe("/api/v1/hr/me/documents/2");
  });

  it("downloads through the own-file address", async () => {
    const created = vi.fn(() => "blob:test");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {}); // jsdom cannot navigate
    const { calls } = open([doc(1)], (c) => (c.url.pathname === "/api/v1/hr/me/documents/1" ? new Response("%PDF-1.4", { status: 200, headers: { "Content-Type": "application/pdf" } }) : null));
    await userEvent.click(await screen.findByRole("button", { name: "Download Document 1" }));
    await vi.waitFor(() => expect(created).toHaveBeenCalled());
    expect(click).toHaveBeenCalledOnce();
    expect(calls.some((c) => c.url.pathname === "/api/v1/hr/me/documents/1")).toBe(true);
  });
});

describe("fileProblem", () => {
  it("checks presence, type, emptiness and the 2 MB limit", () => {
    expect(fileProblem(null)).toBe("Choose a file to upload.");
    expect(fileProblem(new File(["x"], "a.exe"))).toBe("Only PDF, PNG and JPEG files are accepted.");
    expect(fileProblem(new File([], "a.pdf"))).toBe("That file is empty.");
    expect(fileProblem(new File([new Uint8Array(2 * 1024 * 1024 + 1)], "a.pdf"))).toBe("That file is larger than 2 MB.");
    expect(fileProblem(new File([new Uint8Array(10)], "SCAN.PNG"))).toBeNull();
  });
});
