import { afterEach, describe, expect, it, vi, type Mock } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { RequestTypesPage } from "@/features/admin/RequestTypesPage";
import { RequestDetailPage } from "@/features/requests/RequestDetailPage";
import { renderApp } from "@/test/render";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const instance = {
  id: 7, definition_key: "general_request", definition_name: "General HR request", category: "general", title: "Taxi receipt",
  state: "pending_approval", requester_name: "Ayla Demir", created_at: "2026-12-01T09:00:00Z", updated_at: "2026-12-01T09:00:00Z", current_task: "People team",
};
const detail = (flags: Partial<Record<"can_view_documents" | "can_add_documents" | "can_review_documents", boolean>>) => ({
  instance, fields: [], payload: {}, history: [], tasks: [], my_task_id: null, can_cancel: false,
  can_view_documents: true, can_add_documents: false, can_review_documents: false, ...flags,
});
const invoice = {
  id: 31, filename: "invoice.txt", content_type: "text/plain", size_bytes: 180, uploaded_at: "2026-12-01T09:05:00Z", uploaded_by: "Ayla Demir",
  kind: "expense_receipt", kind_label: "Receipt or invoice", suggested_kind: "expense_receipt", matched_keywords: ["invoice", "total", "vat"],
  fields: [{ name: "total_amount", label: "Total amount", value: "1250.00" }, { name: "currency", label: "Currency", value: "TRY" }],
  suggested_fields: [{ name: "total_amount", label: "Total amount", value: "1250.00" }, { name: "currency", label: "Currency", value: "TRY" }],
  review_status: "suggested", reviewed_by: null, reviewed_at: null,
};

function openDetail(flags: Parameters<typeof detail>[0], docs: unknown[] = [invoice]) {
  return renderApp(<Route path="/requests/:id" element={<RequestDetailPage />} />, {
    at: "/requests/7",
    permissions: ["experience:use", "workflow:approve"],
    handler: (url) => (url.pathname.endsWith("/documents") ? docs : url.pathname.includes("/review") ? { ...invoice, review_status: "corrected" } : detail(flags)),
  });
}

const calls = () => (fetch as unknown as Mock).mock.calls as [URL | string, RequestInit | undefined][];

describe("request documents (FR-WORKFLOW-012)", () => {
  it("shows the rule-based reading with a 'suggested, not verified' pill", async () => {
    openDetail({});
    const item = (await screen.findByText("invoice.txt")).closest("li")!;
    expect(within(item).getByText("Suggested, not verified")).toBeInTheDocument();
    expect(within(item).getByText("Receipt or invoice")).toBeInTheDocument();
    expect(within(item).getByText("1250.00")).toBeInTheDocument();
    expect(within(item).getByText(/Matched: invoice, total, vat/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Attach a document")).toBeNull(); // not the requester
    expect(within(item).queryByRole("button", { name: "Check reading" })).toBeNull(); // not an approver
  });

  it("hides the panel from people who may not see the files", async () => {
    const { requested } = openDetail({ can_view_documents: false });
    await screen.findByText("Taxi receipt", { selector: "h1" });
    expect(screen.queryByText("Documents")).toBeNull();
    expect(requested.some((u) => u.pathname.endsWith("/documents"))).toBe(false);
  });

  it("the requester attaches a text or PDF file as multipart; other types are stopped in the browser", async () => {
    const user = userEvent.setup({ applyAccept: false });
    openDetail({ can_add_documents: true }, []);
    const input = await screen.findByLabelText("Attach a document");
    expect(input).toHaveAttribute("accept", expect.stringContaining(".pdf"));
    expect(screen.getByText(/text-based \.pdf file/)).toBeInTheDocument();
    await user.upload(input, new File(["PK"], "scan.docx", { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" }));
    await user.click(screen.getByRole("button", { name: "Attach" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only .txt, .csv and text-based .pdf files are accepted.");

    await user.upload(input, new File(["%PDF-1.7"], "receipt.pdf", { type: "application/pdf" }));
    await user.click(screen.getByRole("button", { name: "Attach" }));
    await waitFor(() => expect(calls().some(([u, init]) => String(u).endsWith("/requests/7/documents") && init?.method === "POST")).toBe(true));
    const [, init] = calls().find(([u, i]) => String(u).endsWith("/requests/7/documents") && i?.method === "POST")!;
    expect(init?.body).toBeInstanceOf(FormData);
    expect(((init?.body as FormData).get("file") as File).name).toBe("receipt.pdf");
  });

  it("an approver corrects a suggested value", async () => {
    const user = userEvent.setup();
    openDetail({ can_review_documents: true });
    await user.click(await screen.findByRole("button", { name: "Check reading" }));
    const total = screen.getByLabelText("Total amount");
    await user.clear(total);
    await user.type(total, "1300.00");
    await user.click(screen.getByRole("button", { name: "Save reading" }));
    await waitFor(() => expect(calls().some(([u]) => String(u).includes("/documents/31/review"))).toBe(true));
    const [, init] = calls().find(([u]) => String(u).includes("/documents/31/review"))!;
    expect(JSON.parse(String(init?.body))).toEqual({
      kind: "expense_receipt",
      fields: [{ name: "total_amount", value: "1300.00" }, { name: "currency", value: "TRY" }],
    });
  });
});

describe("department steps in the request type builder (FR-WORKFLOW-013)", () => {
  it("offers department queues as approvers and saves dept:<code>", async () => {
    const user = userEvent.setup();
    renderApp(<Route path="/admin/request-types" element={<RequestTypesPage />} />, {
      at: "/admin/request-types",
      permissions: ["workflow:admin"],
      handler: (url) =>
        url.pathname.endsWith("/teams")
          ? [{ code: "FIN", name: "Finance", approvers: 2 }, { code: "ITS", name: "IT & Security", approvers: 0 }]
          : url.pathname.endsWith("/definitions") ? [] : null,
    });
    await user.click(await screen.findByRole("button", { name: /New request type/ }));
    await user.type(screen.getByLabelText("Name"), "Laptop purchase");
    const approver = screen.getByLabelText("Approver");
    await waitFor(() => expect(within(approver).getByRole("option", { name: "Finance team" })).toBeInTheDocument());
    await user.selectOptions(approver, "dept:ITS");
    expect(screen.getByText(/Nobody in IT & Security can approve yet/)).toBeInTheDocument();
    await user.selectOptions(approver, "dept:FIN");
    expect(screen.getByText("2 people in Finance can approve.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls().some(([u, i]) => String(u).endsWith("/workflows/definitions") && i?.method === "POST")).toBe(true));
    const [, init] = calls().find(([u, i]) => String(u).endsWith("/workflows/definitions") && i?.method === "POST")!;
    expect(JSON.parse(String(init?.body)).steps).toEqual([{ name: "Line manager approval", assignee: "dept:FIN" }]);
  });
});
