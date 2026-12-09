import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { MyProfilePage } from "./MyProfilePage";
import { apiError, jsonBody, renderMe, type Call } from "./testHarness";
import { bank, me } from "./testData";
import type { EssBankAccount, EssProfileChange, EssProfileChanges } from "@/services/hr/ess";

const change = (over: Partial<EssProfileChange> = {}): EssProfileChange => ({
  id: 3,
  first_name: null,
  last_name: "Yilmaz",
  work_email: null,
  status: "pending",
  requested_at: "2026-11-24T09:00:00Z",
  decided_at: null,
  note: null,
  ...over,
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(
  opts: {
    account?: EssBankAccount;
    patch?: (c: Call) => unknown;
    change?: (c: Call) => unknown;
    changes?: EssProfileChanges;
    profileChange?: (c: Call) => unknown;
  } = {},
) {
  return renderMe(<Route path="/" element={<MyProfilePage />} />, {
    handler: (c) => {
      const p = c.url.pathname;
      if (p === "/api/v1/hr/me") return me();
      if (p === "/api/v1/hr/me/profile-changes") return c.method === "GET" ? (opts.changes ?? { pending_change: null, changes: [] }) : (opts.profileChange?.(c) ?? null);
      if (p === "/api/v1/hr/me/bank-account") return opts.account ?? bank();
      if (p === "/api/v1/hr/me/personal") return opts.patch?.(c) ?? { ...me().profile, ...jsonBody(c) };
      if (p === "/api/v1/hr/me/bank-account/changes") return opts.change?.(c) ?? null;
      return null;
    },
  });
}

describe("ProfileForm", () => {
  it("shows server field errors under the field they belong to", async () => {
    open({ patch: () => apiError(422, "invalid_input", "That phone number is not accepted.", "phone") });
    const phone = await screen.findByLabelText("Mobile phone");
    await userEvent.clear(phone);
    await userEvent.type(phone, "+90 532 111 2233");
    await userEvent.click(screen.getByRole("button", { name: "Save details" }));
    const message = await screen.findByText("That phone number is not accepted.");
    expect(message).toHaveAttribute("role", "alert");
    expect(phone).toHaveAttribute("aria-invalid", "true");
    expect(phone.getAttribute("aria-describedby")).toContain(message.id);
  });

  it("checks the phone format in the browser and sends nothing", async () => {
    const { writes } = open();
    const phone = await screen.findByLabelText("Mobile phone");
    await userEvent.clear(phone);
    await userEvent.type(phone, "call me");
    await userEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(await screen.findByText("Enter a phone number like +90 532 555 0101.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("sends only what changed, and clears an emptied emergency contact with null", async () => {
    const { writes } = open();
    await userEvent.type(await screen.findByLabelText("Emergency contact name"), "Jordan Demir");
    const city = screen.getByLabelText("Home city");
    await userEvent.clear(city);
    await userEvent.type(city, "Izmir");
    await userEvent.click(screen.getByRole("button", { name: "Save details" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.method).toBe("PATCH");
    expect(jsonBody(writes()[0]!)).toEqual({ home_city: "Izmir", emergency_contact_name: "Jordan Demir" });
    expect(await screen.findByText("Details saved")).toBeInTheDocument();
  });

  it("keeps the save button off until something changes", async () => {
    open();
    expect(await screen.findByRole("button", { name: "Save details" })).toBeDisabled();
  });

  it("says that name, job and work email are managed by HR, with a way to ask", async () => {
    open();
    const section = (await screen.findByRole("heading", { name: "Managed by HR" })).closest("section")!;
    expect(within(section).getByText("ayla.demir@corvane.example")).toBeInTheDocument();
    expect(within(section).getByRole("link", { name: "Ask HR for a change" })).toHaveAttribute("href", "/requests/new/general_request");
    expect(screen.queryByLabelText("Job title")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("First name")).not.toBeInTheDocument();
  });
});

describe("Name and work email change", () => {
  it("sends only the fields that changed, and says HR still has to approve", async () => {
    const { writes } = open();
    await userEvent.click(await screen.findByRole("button", { name: "Change name or work email" }));
    const dialog = await screen.findByRole("dialog", { name: "Change name or work email" });
    expect(within(dialog).getByLabelText("First name")).toHaveValue("Ayla");
    expect(within(dialog).getByLabelText("Work email")).toHaveValue("ayla.demir@corvane.example");
    const last = within(dialog).getByLabelText("Last name");
    await userEvent.clear(last);
    await userEvent.type(last, "Yilmaz");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send to HR" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.method).toBe("POST");
    expect(writes()[0]!.url.pathname).toBe("/api/v1/hr/me/profile-changes");
    expect(jsonBody(writes()[0]!)).toEqual({ last_name: "Yilmaz" });
    expect(await screen.findByText("Change sent to HR")).toBeInTheDocument();
  });

  it("sends nothing when no field differs", async () => {
    const { writes } = open();
    await userEvent.click(await screen.findByRole("button", { name: "Change name or work email" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send to HR" }));
    expect(await within(dialog).findByText("Change at least one of the three fields, then send.")).toHaveAttribute("role", "alert");
    expect(writes()).toHaveLength(0);
  });

  it("checks the address in the browser", async () => {
    const { writes } = open();
    await userEvent.click(await screen.findByRole("button", { name: "Change name or work email" }));
    const dialog = await screen.findByRole("dialog");
    const email = within(dialog).getByLabelText("Work email");
    await userEvent.clear(email);
    await userEvent.type(email, "not-an-address");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send to HR" }));
    expect(await within(dialog).findByText("Enter an address like name@company.example.")).toBeInTheDocument();
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(writes()).toHaveLength(0);
  });

  it("shows a taken address under the email field", async () => {
    open({ profileChange: () => apiError(409, "email_taken", "That work e-mail is already in use.") });
    await userEvent.click(await screen.findByRole("button", { name: "Change name or work email" }));
    const dialog = await screen.findByRole("dialog");
    const email = within(dialog).getByLabelText("Work email");
    await userEvent.clear(email);
    await userEvent.type(email, "mert.kaya@corvane.example");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send to HR" }));
    const message = await within(dialog).findByText("That work e-mail is already in use.");
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(email.getAttribute("aria-describedby")).toContain(message.id);
  });

  it("blocks a second request while one is pending, and lists earlier ones with their status", async () => {
    open({
      changes: {
        pending_change: change(),
        changes: [change(), change({ id: 1, last_name: null, work_email: "a.d@corvane.example", status: "rejected", decided_at: "2026-10-02T09:00:00Z", note: "Use the company domain" })],
      },
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Waiting for HR: name Yilmaz");
    expect(screen.getByRole("button", { name: "Change name or work email" })).toBeDisabled();
    expect(screen.getByText("Not approved")).toBeInTheDocument();
    expect(screen.getByText("HR wrote: Use the company domain")).toBeInTheDocument();
  });
});

describe("Bank account", () => {
  it("shows the masked IBAN only", async () => {
    open();
    expect(await screen.findByText("TR** **** **** **** **** **09 81")).toBeInTheDocument();
  });

  it("sends the request to HR and explains that payroll keeps the old account", async () => {
    const { writes } = open();
    await userEvent.click(await screen.findByRole("button", { name: "Change bank account" }));
    const dialog = await screen.findByRole("dialog", { name: "Change bank account" });
    expect(within(dialog).getByLabelText("Name on the account")).toHaveValue("Ayla Demir");
    await userEvent.type(within(dialog).getByLabelText("IBAN"), "TR33 0006 1005 1978 6457 8413 26");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send to HR" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.url.pathname).toBe("/api/v1/hr/me/bank-account/changes");
    expect(jsonBody(writes()[0]!)).toEqual({ iban: "TR33 0006 1005 1978 6457 8413 26", holder_name: "Ayla Demir" });
    expect(await screen.findByText("Change sent to HR")).toBeInTheDocument();
  });

  it("shows an invalid IBAN under the IBAN field and a name mismatch under the name field", async () => {
    let code = "iban_invalid";
    open({ change: () => (code === "iban_invalid" ? apiError(422, "iban_invalid", "The IBAN is not valid.") : apiError(422, "holder_mismatch", "The holder name must match the employee.")) });
    await userEvent.click(await screen.findByRole("button", { name: "Change bank account" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("IBAN"), "TR12 3456 7890 1234 5678");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send to HR" }));
    const ibanMessage = await within(dialog).findByText("The IBAN is not valid.");
    expect(within(dialog).getByLabelText("IBAN")).toHaveAttribute("aria-invalid", "true");
    expect(within(dialog).getByLabelText("IBAN").getAttribute("aria-describedby")).toContain(ibanMessage.id);
    code = "holder_mismatch";
    await userEvent.click(within(dialog).getByRole("button", { name: "Send to HR" }));
    await within(dialog).findByText("The holder name must match the employee.");
    expect(within(dialog).getByLabelText("Name on the account")).toHaveAttribute("aria-invalid", "true");
  });

  it("blocks a second request while one is pending, and lists earlier requests with their status", async () => {
    open({
      account: bank({
        pending_change: { id: 5, iban_masked: "TR** **** **** **** **** **26 41", holder_name: "Ayla Demir", status: "pending", requested_at: "2026-11-24T09:00:00Z", decided_at: null, note: null },
        changes: [
          { id: 5, iban_masked: "TR** **** **** **** **** **26 41", holder_name: "Ayla Demir", status: "pending", requested_at: "2026-11-24T09:00:00Z", decided_at: null, note: null },
          { id: 2, iban_masked: "TR** **** **** **** **** **11 22", holder_name: "Ayla Demir", status: "rejected", requested_at: "2026-10-01T09:00:00Z", decided_at: "2026-10-02T09:00:00Z", note: "Name does not match" },
        ],
      }),
    });
    expect(await screen.findByRole("button", { name: "Change bank account" })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent("Waiting for HR");
    expect(screen.getByText("Not approved")).toBeInTheDocument();
    expect(screen.getByText("HR wrote: Name does not match")).toBeInTheDocument();
  });

  it("explains when there is no account, and when the request fails to load", async () => {
    open({ account: bank({ has_account: false, iban_masked: null, holder_name: null, updated_at: null }) });
    expect(await screen.findByText(/No bank account on file yet/)).toBeInTheDocument();
    cleanup();
    renderMe(<Route path="/" element={<MyProfilePage />} />, {
      handler: (c) => (c.url.pathname === "/api/v1/hr/me" ? me() : apiError(500, "internal_error", "An unexpected error occurred.")),
    });
    expect(await screen.findByText("This didn't load")).toBeInTheDocument();
  });
});
