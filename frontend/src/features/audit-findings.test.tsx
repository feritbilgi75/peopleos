/// <reference types="node" />
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { AppShell } from "@/layouts/AppShell";
import { CopilotPage } from "@/features/copilot/CopilotPage";
import { SurveyRespondPage } from "@/features/engagement/SurveysPage";
import { GrowthPage } from "@/features/growth/GrowthPage";
import { PoliciesPage } from "@/features/policies/PoliciesPage";
import { ApprovalsPage } from "@/features/requests/ApprovalsPage";
import { RequestDetailPage } from "@/features/requests/RequestDetailPage";
import { TalentPage } from "@/features/talent/TalentPage";
import { failure, Here, renderApp } from "@/test/render";

// Vitest runs with css: false, so ?raw would be empty; read the stylesheet from disk.
const motionCss = readFileSync(resolve(process.cwd(), "src/styles/motion.css"), "utf8");

beforeAll(() => {
  window.HTMLElement.prototype.scrollIntoView = () => {}; // jsdom has none; the chat scrolls to the newest message
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const instance = (id: number, title = `Request ${id}`) => ({
  id, title, definition_name: "General request", requester_name: "Ayla Demir", state: "pending_approval",
  current_task: "Line manager approval", created_at: "2026-11-20T09:00:00Z",
});
const analysis = {
  employee_id: 7, employee_name: "Ayla Demir", job_title: "Software Engineer", role_key: "senior", role_title: "Senior software engineer",
  score: 75, explanation: "Score 75 of 100.", courses: [],
  breakdown: [{ skill_key: "python", skill_name: "Python", required: 4, actual: 2, weight: 5, max_points: 62.5, points: 31.3, gap: 2 }],
};
const role = { key: "senior", title: "Senior software engineer", description: "", skills: [] };

describe("1. a request opens from the keyboard", () => {
  const inbox = [{ task_id: 1, kind: "approval", task_name: "Line manager approval", waiting_since: "2026-11-20T09:00:00Z", instance: instance(7, "Hardware refresh") }];
  const routes = (
    <>
      <Route path="/approvals" element={<ApprovalsPage />} />
      <Route path="/requests/:id" element={<Here />} />
    </>
  );

  it("the title is a link: Tab reaches it and Enter opens the request", async () => {
    const user = userEvent.setup();
    renderApp(routes, { at: "/approvals", permissions: ["workflow:approve"], handler: () => inbox });
    const link = await screen.findByRole("link", { name: "Hardware refresh" });
    await user.tab();
    expect(link).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(await screen.findByTestId("here")).toHaveTextContent("/requests/7");
  });
});

describe("2. all requests are paged, not cut off", () => {
  const page = (offset: number) => ({
    items: Array.from({ length: offset === 0 ? 25 : 5 }, (_, i) => instance(offset + i + 1)),
    total: 30, limit: 25, offset,
  });

  it("asks for 25 at a time and the next page carries on where the first ended", async () => {
    const user = userEvent.setup();
    const { requested } = renderApp(<Route path="/approvals" element={<ApprovalsPage />} />, {
      at: "/approvals",
      permissions: ["workflow:approve", "workflow:read:all"],
      handler: (url) => (url.pathname === "/api/v1/workflows/requests" ? page(Number(url.searchParams.get("offset"))) : []),
    });
    await user.click(await screen.findByRole("tab", { name: "All requests" }));
    expect(await screen.findByText("1–25 of 30")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("26–30 of 30")).toBeInTheDocument();
    const lists = requested.filter((u) => u.pathname === "/api/v1/workflows/requests");
    expect(lists.map((u) => [u.searchParams.get("limit"), u.searchParams.get("offset")])).toEqual([["25", "0"], ["25", "25"]]);
  });
});

describe("3. previous questions are reachable on a phone", () => {
  it("a button opens the list as a sheet and choosing a question closes it", async () => {
    const user = userEvent.setup();
    renderApp(
      <>
        <Route path="/copilot" element={<CopilotPage />} />
        <Route path="/copilot/:conversationId" element={<><Here /><CopilotPage /></>} />
      </>,
      {
        at: "/copilot",
        permissions: ["experience:use"],
        handler: (url) => (url.pathname === "/api/v1/copilot/conversations" ? [{ id: 4, title: "Carry over holidays", updated_at: "2026-11-20T09:00:00Z" }] : []),
      },
    );
    await user.click(await screen.findByRole("button", { name: "Previous questions" }));
    const sheet = await screen.findByRole("dialog", { name: "Previous questions" });
    await user.click(await within(sheet).findByRole("link", { name: /Carry over holidays/ }));
    expect(await screen.findByTestId("here")).toHaveTextContent("/copilot/4");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("4. empty and failed lists say so", () => {
  it("my skills: nothing assessed yet", async () => {
    renderApp(<Route path="/" element={<GrowthPage />} />, { permissions: ["experience:use"], handler: () => [] });
    const empty = (await screen.findByText("No skills assessed yet")).closest("div");
    expect(empty).toHaveClass("enter"); // new visible elements get the entrance motion
  });

  it("policies: nothing published yet", async () => {
    renderApp(<Route path="/" element={<PoliciesPage />} />, { permissions: ["experience:use"], handler: () => [] });
    expect(await screen.findByText("No policies published yet")).toBeInTheDocument();
  });

  it("role profiles: empty, and an error with a way to retry", async () => {
    const user = userEvent.setup();
    let fail = false;
    renderApp(<Route path="/" element={<TalentPage />} />, {
      permissions: ["talent:recommend", "talent:configure"],
      handler: (url) => (url.pathname === "/api/v1/decision/roles" && fail ? failure() : []),
    });
    await user.click(await screen.findByRole("tab", { name: "Role profiles" }));
    expect(await screen.findByText("No role profiles yet")).toBeInTheDocument();
    fail = true;
    await user.click(screen.getByRole("tab", { name: "Role match" }));
    await user.click(screen.getByRole("tab", { name: "Role profiles" }));
    // The cached empty list stays visible while it refetches; the failure then replaces it.
    expect(await screen.findByRole("alert")).toHaveTextContent("This didn't load");
  });

  it("notification bell: a failed inbox shows an error, not a silent empty menu", async () => {
    const user = userEvent.setup();
    renderApp(
      <Route element={<AppShell />}><Route index element={<p>content</p>} /></Route>,
      { permissions: ["experience:use"], handler: (url) => (url.pathname === "/api/v1/notifications" ? failure() : null) },
    );
    const bell = await screen.findByRole("button", { name: "Notifications" });
    await user.click(bell);
    expect(await screen.findByRole("alert")).toHaveTextContent("This didn't load");
    expect(screen.queryByText(/Nothing yet/)).toBeNull();
  });
});

describe("5. a scale question is one group, named by its question", () => {
  it("has no unnamed radiogroup inside the fieldset", async () => {
    const survey = { id: 3, title: "Pulse", description: "", status: "open", anonymous: false, responded: false, questions: [{ id: 11, ordinal: 1, kind: "scale", prompt: "How was the week?" }] };
    renderApp(<Route path="/surveys/:id" element={<SurveyRespondPage />} />, { at: "/surveys/3", permissions: ["experience:use"], handler: () => survey });
    const group = await screen.findByRole("group", { name: /How was the week\?/ });
    expect(within(group).getAllByRole("radio")).toHaveLength(5);
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });
});

describe("6. the back link returns to where the request was opened from", () => {
  const detail = (my_task_id: number | null) => ({ instance: instance(7), fields: [], payload: {}, history: [], tasks: [], my_task_id, can_cancel: false });
  const open = (at: string | { pathname: string; state?: unknown }, my_task_id: number | null = null) =>
    renderApp(<Route path="/requests/:id" element={<RequestDetailPage />} />, { at, permissions: ["workflow:approve"], handler: () => detail(my_task_id) });

  it("from Approvals it goes back to Approvals", async () => {
    open({ pathname: "/requests/7", state: { from: "approvals" } });
    expect(await screen.findByRole("link", { name: "Approvals" })).toHaveAttribute("href", "/approvals");
  });

  it("with no origin it goes to My requests, or to Approvals for someone who holds a step", async () => {
    open("/requests/7");
    expect(await screen.findByRole("link", { name: "My requests" })).toHaveAttribute("href", "/requests");
    cleanup();
    open("/requests/7", 12);
    expect(await screen.findByRole("link", { name: "Approvals" })).toHaveAttribute("href", "/approvals");
  });
});

describe("7. the retired scope state is gone from the navigation", () => {
  // The marker follows the platform catalogue (Modules 1-3 were architecture-only when this
  // test was written; they are built now and the catalogue says so when it is updated).
  const catalogue = (status: string) => (url: URL) =>
    url.pathname === "/api/v1/modules"
      ? { scope_notice: "", platform: [], modules: [{ key: "core-hr", number: 1, name: "Core HR", purpose: "", status, features: [] }] }
      : { items: [], unread: 0 };

  it("a module the catalogue lists as architecture-only carries its marker", async () => {
    renderApp(<Route element={<AppShell />}><Route index element={<p>content</p>} /></Route>, { permissions: [], handler: catalogue("architecture_only") });
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(await within(nav).findAllByTitle("Architecture only")).toHaveLength(1);
    expect(within(nav).queryByTitle("Awaiting scope confirmation")).toBeNull();
  });

  it("a built module carries no marker", async () => {
    const { requested } = renderApp(<Route element={<AppShell />}><Route index element={<p>content</p>} /></Route>, { permissions: [], handler: catalogue("implemented") });
    const nav = await screen.findByRole("navigation", { name: "Main" });
    await waitFor(() => expect(requested.some((u) => u.pathname === "/api/v1/modules")).toBe(true));
    expect(within(nav).queryByTitle("Architecture only")).toBeNull();
  });
});

describe("8. employee analysis in Talent decisions", () => {
  it("finds a person, picks a role and shows the score with its breakdown", async () => {
    const user = userEvent.setup();
    const { requested } = renderApp(<Route path="/" element={<TalentPage />} />, {
      permissions: ["talent:recommend"],
      handler: (url) => {
        if (url.pathname === "/api/v1/decision/roles") return [role];
        if (url.pathname === "/api/v1/directory/employees")
          return { items: [{ id: 7, first_name: "Ayla", last_name: "Demir", job_title: "Software Engineer", department_id: 1, department_name: "Engineering", work_email: "a@x", location: "Remote", manager_id: null }], total: 1, limit: 6, offset: 0 };
        if (url.pathname === "/api/v1/decision/employees/7/analysis") return analysis;
        return [];
      },
    });
    await user.click(await screen.findByRole("tab", { name: "Employee analysis" }));
    await user.type(screen.getByLabelText("Employee"), "ayl");
    await user.click(await screen.findByRole("button", { name: /Ayla Demir/ }));
    expect(screen.queryByRole("list", { name: "People found" })).toBeNull(); // the matches step aside once one is picked
    await user.selectOptions(await screen.findByLabelText("Role profile"), "senior");
    expect(await screen.findByText("75.0")).toBeInTheDocument();
    expect(screen.getByText("2 below")).toBeInTheDocument();
    const call = requested.find((u) => u.pathname === "/api/v1/decision/employees/7/analysis");
    expect(call?.searchParams.get("role_key")).toBe("senior");
  });
});

describe("entrance motion", () => {
  it("is switched off for reduced motion and carries no hand-picked curve", () => {
    expect(motionCss).toMatch(/prefers-reduced-motion: reduce\) \{\s*\.enter \{ animation: none; \}/);
    expect(motionCss).not.toMatch(/cubic-bezier|ease-(in|out)/);
  });
});
