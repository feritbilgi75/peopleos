import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/services/api";
import { hrisApi } from "./hris";

const pdf = () => new File(["%PDF-1.4 demo"], "offer.pdf", { type: "application/pdf" });
const upload = { file: pdf(), category: "contract", title: "Offer letter", visibility: "hr_only" };

function stubFetch(answer: () => Response | Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(answer()));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const ok = (body: unknown, status = 201) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  document.cookie = "peopleos_csrf=token-123";
});
afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "peopleos_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("hrisApi.uploadDocument", () => {
  it("sends the CSRF header and leaves Content-Type to the browser", async () => {
    const fetchMock = stubFetch(() => ok({ id: 1 }));
    await hrisApi.uploadDocument(9, upload);
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe("/api/v1/hr/employees/9/documents");
    expect(init?.method).toBe("POST");
    expect(init?.credentials).toBe("same-origin");
    const headers = init?.headers as Record<string, string>;
    expect(headers["X-PeopleOS-CSRF"]).toBe("token-123");
    // A hand-written multipart Content-Type has no boundary, and the server could not read the body.
    expect(Object.keys(headers).map((k) => k.toLowerCase())).not.toContain("content-type");
  });

  it("sends the file and the three text fields as form data", async () => {
    const fetchMock = stubFetch(() => ok({ id: 1 }));
    await hrisApi.uploadDocument(9, upload);
    const form = fetchMock.mock.calls[0]![1]!.body as FormData;
    expect(form).toBeInstanceOf(FormData);
    expect((form.get("file") as File).name).toBe("offer.pdf");
    expect(form.get("category")).toBe("contract");
    expect(form.get("title")).toBe("Offer letter");
    expect(form.get("visibility")).toBe("hr_only");
  });

  it("turns the server's error body into an ApiError with its code and field", async () => {
    stubFetch(() => new Response(JSON.stringify({ error: { code: "file_type", message: "Only PDF, PNG and JPEG files are accepted.", request_id: "r-1", details: { field: "file" } } }), { status: 422 }));
    const err = await hrisApi.uploadDocument(9, upload).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 422, code: "file_type", field: "file", requestId: "r-1", message: "Only PDF, PNG and JPEG files are accepted." });
  });

  it("reports a refused file size even when the body is not JSON", async () => {
    stubFetch(() => new Response("<html>Request Entity Too Large</html>", { status: 413 }));
    await expect(hrisApi.uploadDocument(9, upload)).rejects.toMatchObject({ status: 413, message: "Request failed (413)." });
  });

  it("reports a lost connection as status 0", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(hrisApi.uploadDocument(9, upload)).rejects.toMatchObject({ status: 0, code: "network_error" });
  });
});

describe("hrisApi.downloadDocument", () => {
  it("fetches the file with the session and saves it under its own name", async () => {
    const fetchMock = stubFetch(() => new Response(new Blob(["%PDF"]), { status: 200 }));
    const createUrl = vi.fn(() => "blob:demo");
    const revokeUrl = vi.fn();
    // jsdom has no blob URLs; put stand-ins on URL for this test only.
    const before = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
    URL.createObjectURL = createUrl;
    URL.revokeObjectURL = revokeUrl;
    const saved: string[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      saved.push(`${this.download}|${this.href}`);
    });
    try {
      await hrisApi.downloadDocument(9, { id: 5, filename: "contract.pdf" });
    } finally {
      URL.createObjectURL = before.create;
      URL.revokeObjectURL = before.revoke;
    }
    expect(String(fetchMock.mock.calls[0]![0])).toBe("/api/v1/hr/employees/9/documents/5");
    expect(fetchMock.mock.calls[0]![1]).toMatchObject({ method: "GET", credentials: "same-origin" });
    expect(saved).toEqual(["contract.pdf|blob:demo"]);
    expect(revokeUrl).toHaveBeenCalledWith("blob:demo");
    expect(document.querySelector("a[download]")).toBeNull(); // the temporary link is gone
    click.mockRestore();
  });

  it("does not save anything when the server refuses", async () => {
    stubFetch(() => new Response(JSON.stringify({ error: { code: "permission_denied", message: "No." } }), { status: 403 }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await expect(hrisApi.downloadDocument(9, { id: 5, filename: "contract.pdf" })).rejects.toMatchObject({ status: 403 });
    expect(click).not.toHaveBeenCalled();
    click.mockRestore();
  });
});

describe("hrisApi JSON endpoints", () => {
  it("send CSRF and a JSON body on writes, and use the right verbs and addresses", async () => {
    const fetchMock = stubFetch(() => ok({}, 200));
    await hrisApi.updateEmployee(9, { job_title: "Lead" });
    await hrisApi.terminate(9, { termination_date: "2026-11-01", reason: "resignation" });
    await hrisApi.removeQualification(9, 3);
    const seen = fetchMock.mock.calls.map(([url, init]) => `${init?.method} ${new URL(String(url), "http://x").pathname}`);
    expect(seen).toEqual([
      "PATCH /api/v1/hr/employees/9",
      "POST /api/v1/hr/employees/9/terminate",
      "DELETE /api/v1/hr/employees/9/qualifications/3",
    ]);
    for (const [, init] of fetchMock.mock.calls) expect((init?.headers as Record<string, string>)["X-PeopleOS-CSRF"]).toBe("token-123");
    expect(JSON.parse(String(fetchMock.mock.calls[0]![1]!.body))).toEqual({ job_title: "Lead" });
  });
});
