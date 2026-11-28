import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { MyTeamPage } from "./MyTeamPage";
import { apiError, jsonBody, renderMe, type Call } from "./testHarness";
import { team } from "./testData";
import type { EssTeam } from "@/services/hr/ess";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(t: EssTeam, extra?: (c: Call) => unknown, inbox: unknown[] = []) {
  return renderMe(<Route path="/" element={<MyTeamPage />} />, {
    permissions: ["directory:read", "ess:use", "employee:read:team", "time:approve"],
    handler: (c) => {
      if (c.url.pathname === "/api/v1/hr/team") return t;
      if (c.url.pathname === "/api/v1/workflows/inbox") return inbox;
      return extra?.(c) ?? null;
    },
  });
}

describe("MyTeamPage", () => {
  it("lists the team with leave left and this week's status, and never any pay", async () => {
    open(team());
    const list = (await screen.findByRole("heading", { name: "Your team" })).closest("section")!;
    expect(within(list).getByText("Ayla Demir")).toBeInTheDocument();
    expect(within(list).getByText("10 of 14 annual days left")).toBeInTheDocument();
    expect(within(list).getByText("Waiting for approval")).toBeInTheDocument();
    expect(within(list).getByText(/38 h 30 min this week/)).toBeInTheDocument();
    expect(within(list).getByText("Reports through another manager")).toBeInTheDocument();
    expect(within(list).getByText("Flexible work request")).toBeInTheDocument();
    expect(within(list).getByRole("link", { name: "ayla.demir@corvane.example" })).toHaveAttribute("href", "mailto:ayla.demir@corvane.example");
    expect(document.body.textContent).not.toMatch(/salary|annual base|gross|bonus|compensation/i);
  });

  it("shows absences only as absent", async () => {
    open(team());
    const calendar = (await screen.findByRole("heading", { name: "Away and flexible days" })).closest("section")!;
    expect(within(calendar).getByText("Absent")).toBeInTheDocument();
    expect(within(calendar).getByText("Zeynep Okafor")).toBeInTheDocument();
    expect(within(within(calendar).getByRole("list")).queryByText(/sick/i)).not.toBeInTheDocument();
  });

  it("approves hours in one click", async () => {
    const { writes } = open(team(), (c) => (c.url.pathname.endsWith("/decide") ? { ok: true } : null));
    await userEvent.click(await screen.findByRole("button", { name: "Approve hours of Ayla Demir" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.url.pathname).toBe("/api/v1/hr/time/timesheets/204/decide");
    expect(jsonBody(writes()[0]!)).toEqual({ decision: "approve", note: null });
  });

  it("asks for a note before sending hours back", async () => {
    const { writes } = open(team(), (c) => (c.url.pathname.endsWith("/decide") ? { ok: true } : null));
    await userEvent.click(await screen.findByRole("button", { name: "Send back hours of Ayla Demir" }));
    const dialog = await screen.findByRole("dialog", { name: "Send hours back" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Send back" }));
    expect(await within(dialog).findByText("Say why, in at least three characters.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
    await userEvent.type(within(dialog).getByLabelText("Note for the employee"), "Friday looks wrong");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send back" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(jsonBody(writes()[0]!)).toEqual({ decision: "reject", note: "Friday looks wrong" });
  });

  it("decides a flexible-work request through the flex endpoint", async () => {
    const { writes } = open(team(), (c) => (c.url.pathname.includes("/flex/") ? { ok: true } : null));
    await userEvent.click(await screen.findByRole("button", { name: "Approve flexible work of Zeynep Okafor" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]!.url.pathname).toBe("/api/v1/hr/flex/7/decide");
  });

  it("shows the server's refusal when a decision fails", async () => {
    open(team(), () => apiError(403, "access_denied", "You do not have access to this resource."));
    await userEvent.click(await screen.findByRole("button", { name: "Approve hours of Ayla Demir" }));
    expect(await screen.findByText("Not saved")).toBeInTheDocument();
    expect(screen.getByText(/You do not have access to this resource/)).toBeInTheDocument();
  });

  it("counts requests that wait in Module 4's Approvals and links there", async () => {
    open(team(), undefined, [{ task_id: 1 }, { task_id: 2 }]);
    const link = await screen.findByRole("link", { name: /2 leave or HR requests wait in Approvals/ });
    expect(link).toHaveAttribute("href", "/approvals");
  });

  it("says nothing waits, and shows empty states for an empty team", async () => {
    open(team({ members: [], calendar: [], pending_timesheets: [], pending_flex: [] }));
    expect(await screen.findByText("Nothing is waiting for you.")).toBeInTheDocument();
    expect(screen.getByText("No one reports to you yet")).toBeInTheDocument();
    expect(screen.getByText(/No one is away or on a flexible arrangement/)).toBeInTheDocument();
  });

  it("shows loading and error states", async () => {
    renderMe(<Route path="/" element={<MyTeamPage />} />, { handler: () => new Promise(() => {}) });
    expect(screen.getByLabelText("Loading your team")).toHaveAttribute("aria-busy", "true");
    cleanup();
    renderMe(<Route path="/" element={<MyTeamPage />} />, { handler: () => apiError(403, "access_denied", "You do not have access to this resource.") });
    expect(await screen.findByText("Your role doesn't include access to this")).toBeInTheDocument();
  });
});
