import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { AttritionEmployeePage } from "@/features/analytics/AttritionEmployeePage";
import { AttritionModelsPage } from "@/features/analytics/AttritionModelsPage";
import { AttritionPage } from "@/features/analytics/AttritionPage";
import { failure, renderApp, type Handler } from "@/test/render";
import { department, modelRun, riskDetail, riskPage, riskSummary } from "@/test/analyticsFixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ADMIN = ["analytics:read:all", "attrition:read", "attrition:model:manage"];
const SPECIALIST = ["analytics:read:all", "analytics:cost:read", "analytics:plan"];
const MANAGER = ["analytics:read:team"];
const SYNTH = "Trained on synthetic demo data. These numbers say nothing about real people.";

const writes = () =>
  (globalThis.fetch as unknown as { mock: { calls: [unknown, RequestInit?][] } }).mock.calls
    .filter((c) => c[1]?.method && c[1].method !== "GET")
    .map((c) => ({ method: c[1]!.method!, path: new URL(String(c[0]), "http://localhost").pathname, body: c[1]!.body ? JSON.parse(String(c[1]!.body)) : undefined }));

const active = modelRun(3, { status: "active", activated_at: "2026-11-26T08:00:00Z" });

const attrition = (over: Record<string, unknown> = {}): Handler => (url) => {
  const p = url.pathname;
  if (p in over) return over[p];
  if (p === "/api/v1/analytics/attrition/models") return [active];
  if (p === "/api/v1/analytics/attrition/summary") return riskSummary();
  if (p === "/api/v1/analytics/attrition/scores") return riskPage();
  if (p === "/api/v1/directory/departments") return [department(1, "Engineering"), department(2, "Legal")];
  return null;
};

const openPage = (permissions: string[], handler: Handler = attrition()) =>
  renderApp(<Route path="/analytics/attrition" element={<AttritionPage />} />, { at: "/analytics/attrition", permissions, handler });

describe("attrition overview for an HR admin", () => {
  it("always shows the synthetic-data label and notice", async () => {
    openPage(ADMIN);
    const note = (await screen.findAllByRole("note")).find((n) => n.textContent?.includes("Synthetic data"))!;
    expect(note).toHaveTextContent(SYNTH);
  });

  it("shows the model card and the metrics as a table", async () => {
    openPage(ADMIN);
    expect(await screen.findByText("Model card")).toBeInTheDocument();
    expect(screen.getByText("Show HR which groups may need attention. It does not decide anything.")).toBeInTheDocument();
    expect(screen.getByText("Age")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "How well the model predicted on rows it had not seen" });
    expect(within(table).getByText("Test AUC").closest("tr")).toHaveTextContent("0.74");
    expect(within(table).getByText("Rows used to train and to test").closest("tr")).toHaveTextContent("900 and 300");
  });

  it("draws the factor weights around zero with a sentence in plain words", async () => {
    openPage(ADMIN);
    const fig = await screen.findByRole("figure", { name: "What moves the score" });
    expect(within(fig).getByText("Largest push towards leaving: Unplanned absence days (+0.31). Largest push towards staying: Months in the company (−0.62).")).toBeInTheDocument();
    expect(within(fig).getByText(/A weight is not a cause/)).toBeInTheDocument();
  });

  it("shows department risk, with a hidden department written as hidden", async () => {
    openPage(ADMIN);
    const fig = await screen.findByRole("figure", { name: "Average risk by department" });
    expect(await within(fig).findByText(/Engineering has the highest average risk, at 14.0%\. 1 department is hidden\./)).toBeInTheDocument();
    const table = within(fig).getByRole("table", { name: "Average risk and high-risk share by department" });
    expect(within(table).getByText("Legal").closest("tr")).toHaveTextContent("Hidden: fewer than 5 people");
    expect(within(table).getByText("Engineering").closest("tr")).toHaveTextContent("14.0%");
  });

  it("lists people with their band and score, each a link, and the human-decision note", async () => {
    openPage(ADMIN);
    const link = await screen.findByRole("link", { name: "Ece Yildiz" });
    expect(link).toHaveAttribute("href", "/analytics/attrition/11");
    const row = link.closest("tr")!;
    expect(row).toHaveTextContent("High risk");
    expect(row).toHaveTextContent("42.0%");
    expect(row).toHaveTextContent("Months in the company");
    expect(screen.getByText(/It never triggers an action/)).toBeInTheDocument();
  });

  it("filters by department and band and pages through the list", async () => {
    const { requested } = openPage(ADMIN, attrition({ "/api/v1/analytics/attrition/scores": riskPage({ total: 60 }) }));
    await screen.findByRole("link", { name: "Ece Yildiz" });
    await userEvent.selectOptions(screen.getByLabelText("Band"), "high");
    await vi.waitFor(() => expect(requested.filter((u) => u.pathname.endsWith("/scores")).at(-1)!.searchParams.get("band")).toBe("high"));
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await vi.waitFor(() => {
      const last = requested.filter((u) => u.pathname.endsWith("/scores")).at(-1)!;
      expect(last.searchParams.get("offset")).toBe("25");
      expect(last.searchParams.get("limit")).toBe("25");
      expect(last.searchParams.get("band")).toBe("high");
    });
  });

  it("links to the models page", async () => {
    openPage(ADMIN);
    expect(await screen.findByRole("link", { name: "Train or activate a model" })).toHaveAttribute("href", "/analytics/attrition/models");
  });

  it("says no model is active when the summary returns 409, and still shows the synthetic label", async () => {
    openPage(ADMIN, attrition({ "/api/v1/analytics/attrition/summary": failure(409, "No active model."), "/api/v1/analytics/attrition/scores": failure(409, "No active model."), "/api/v1/analytics/attrition/models": [modelRun(2)] }));
    expect(await screen.findAllByText("No model is active yet")).not.toHaveLength(0);
    expect(screen.getByText("No model is active")).toBeInTheDocument();
    expect(screen.getByText("Synthetic data")).toBeInTheDocument();
  });

  it("shows an error with a retry when the summary fails", async () => {
    openPage(ADMIN, attrition({ "/api/v1/analytics/attrition/summary": failure(500, "Summary is down.") }));
    const fig = await screen.findByRole("figure", { name: "Average risk by department" });
    expect(await within(fig).findByRole("alert")).toHaveTextContent("Summary is down.");
  });

  it("shows a loading state in the department figure before the summary arrives", async () => {
    openPage(ADMIN);
    const fig = await screen.findByRole("figure", { name: "Average risk by department" });
    expect(within(fig).getByRole("status")).toHaveTextContent("Loading Average risk by department");
  });
});

describe("attrition overview without individual access", () => {
  it("an HR specialist sees department aggregates and the label, but no list of people and no request for one", async () => {
    const { requested } = openPage(SPECIALIST);
    await screen.findByRole("figure", { name: "Average risk by department" });
    await screen.findByText("Synthetic data");
    expect(screen.queryByText("People with a score")).toBeNull();
    expect(screen.queryByRole("link", { name: "Ece Yildiz" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Train or activate a model" })).toBeNull();
    expect(requested.some((u) => u.pathname.endsWith("/attrition/scores"))).toBe(false);
    expect(requested.some((u) => u.pathname.endsWith("/attrition/models"))).toBe(false);
  });

  it("a manager gets the 403 page and nothing is requested", async () => {
    const { requested } = openPage(MANAGER);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.startsWith("/api/v1/analytics"))).toBe(false);
  });
});

describe("attrition models", () => {
  const candidate = modelRun(4, { trained_at: "2026-11-27T08:00:00Z" });
  const weak = modelRun(5, { metrics: { ...modelRun(5).metrics, auc: 0.55 } });
  const retired = modelRun(1, { status: "retired" });
  const open = (permissions: string[], list: unknown = [candidate, active, retired]) =>
    renderApp(<Route path="/analytics/attrition/models" element={<AttritionModelsPage />} />, {
      at: "/analytics/attrition/models", permissions,
      handler: (u) => (u.pathname === "/api/v1/analytics/attrition/models" ? list : u.pathname.endsWith("/activate") ? { model: { ...candidate, status: "active" }, scored: 240 } : null),
    });

  it("lists runs with status text, test AUC, row counts and a synthetic label on each", async () => {
    open(ADMIN);
    const row = (await screen.findByText("Model 4")).closest("tr")!;
    expect(row).toHaveTextContent("Candidate");
    expect(row).toHaveTextContent("0.74");
    expect(row).toHaveTextContent("900, 300");
    expect(screen.getAllByText("Synthetic data").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText("Model 3").closest("tr")).toHaveTextContent("Active");
    expect(screen.getByText("Model 1").closest("tr")).toHaveTextContent("Retired");
  });

  it("trains on request", async () => {
    open(ADMIN);
    await userEvent.click(await screen.findByRole("button", { name: "Train a new model" }));
    await vi.waitFor(() => expect(writes().some((w) => w.method === "POST" && w.path === "/api/v1/analytics/attrition/models")).toBe(true));
  });

  it("asks before activating, then activates the model", async () => {
    open(ADMIN);
    await userEvent.click(await screen.findByRole("button", { name: "Activate model 4" }));
    expect(await screen.findByText(/Every current employee is scored with this model/)).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Activate" }));
    await vi.waitFor(() => expect(writes().some((w) => w.path === "/api/v1/analytics/attrition/models/4/activate")).toBe(true));
  });

  it("will not activate a model under the AUC floor, and says why", async () => {
    open(ADMIN, [weak]);
    expect(await screen.findByText("Below 0.60, so it cannot be activated.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Activate model 5" })).toBeDisabled();
  });

  it("deactivates the active model", async () => {
    open(ADMIN);
    await userEvent.click(await screen.findByRole("button", { name: "Deactivate model 3" }));
    await vi.waitFor(() => expect(writes().some((w) => w.path === "/api/v1/analytics/attrition/models/3/deactivate")).toBe(true));
  });

  const group = (label: string, n: number | null, rate: number | null, recall: number | null) =>
    ({ label, n, rows: n === null ? null : n * 3, leavers: n === null ? null : 7, selection_rate: rate, recall, suppressed: n === null });
  const ageAudit = (review: boolean, leftOut = 0) => ({
    review_needed: review,
    notice: "Audit by age band. The model never uses age: it is not a model feature and it does not enter any score. Age is read here only to audit the model, because a gap between age groups cannot be measured without knowing each person's age group.",
    unavailable: ["Gender is not held in the HR data, so it cannot be audited."],
    dimensions: [
      { key: "age_band", label: "Age band", selection_gap: review ? 0.31 : 0.04, recall_gap: null, review_needed: review, left_out_people: leftOut,
        groups: [group("Under 30", 22, review ? 0.5 : 0.33, null), group("30 to 44", 90, review ? 0.19 : 0.35, 0.6), group("45 or older", null, null, null)] },
    ],
  });
  const fairness = (review: boolean, audit = ageAudit(false)) => ({
    rows: 300, threshold: 0.31, min_group_size: 5, max_gap: 0.2, review_needed: review, age_audit: audit,
    notice: "The main check groups people by department and by time in the company. Groups with fewer than 5 people are hidden.",
    dimensions: [
      { key: "department", label: "Department", selection_gap: review ? 0.34 : 0.05, recall_gap: null, review_needed: review,
        groups: [group("Engineering", 60, 0.42, 0.7), group("Sales", 40, review ? 0.08 : 0.37, null), group("Legal", null, null, null)] },
      { key: "tenure_band", label: "Time in the company", selection_gap: null, recall_gap: null, review_needed: false, groups: [group("Under 1 year", 20, 0.3, 0.5)] },
    ],
  });
  const openFairness = (body: unknown) =>
    renderApp(<Route path="/analytics/attrition/models" element={<AttritionModelsPage />} />, {
      at: "/analytics/attrition/models", permissions: ADMIN,
      handler: (u) => (u.pathname === "/api/v1/analytics/attrition/models" ? [candidate, active] : u.pathname === "/api/v1/analytics/attrition/models/3" ? body : null),
    });

  it("shows a plain group check for the active model, with small groups hidden", async () => {
    openFairness({ ...active, fairness: fairness(false) });
    expect(await screen.findByRole("heading", { name: "Group check for model 3" })).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "Share flagged and leavers flagged, by department" });
    expect(within(table).getByText("Engineering").closest("tr")).toHaveTextContent("60");
    expect(within(table).getByText("Engineering").closest("tr")).toHaveTextContent("42.0%");
    expect(within(table).getByText("Engineering").closest("tr")).toHaveTextContent("70.0%");
    expect(within(table).getByText("Sales").closest("tr")).toHaveTextContent("Too few leavers");
    expect(within(table).getByText("Legal").closest("tr")).toHaveTextContent("Hidden: fewer than 5 people");
    expect(screen.getByText(/Highest minus lowest share flagged: 5.0 points/)).toBeInTheDocument();
    expect(screen.getAllByText("Within 20.0 points")).toHaveLength(2); // department and the age audit
    expect(screen.queryByText("Review needed")).not.toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Share flagged and leavers flagged, by time in the company" })).toBeInTheDocument();
  });

  it("warns, in text, when a gap is over the limit, and says it decides nothing", async () => {
    openFairness({ ...active, fairness: fairness(true) });
    expect(await screen.findByText("Review needed")).toBeInTheDocument();
    expect(screen.getByText(/it changes nothing by itself/)).toBeInTheDocument();
    expect(screen.getByText("Review needed: gap over 20.0 points")).toBeInTheDocument();
    expect(writes()).toHaveLength(0); // the check is read-only
  });

  it("shows the age audit as its own section, says why age is read, and hides small bands", async () => {
    openFairness({ ...active, fairness: fairness(false, ageAudit(false, 3)) });
    const section = (await screen.findByRole("heading", { name: "Audit by age band" })).closest("section")!;
    expect(within(section).getByText(/cannot be measured without knowing each person's age group/)).toBeInTheDocument();
    expect(within(section).getByText(/The model never uses age/)).toBeInTheDocument();
    const table = within(section).getByRole("table", { name: "Share flagged and leavers flagged, by age band" });
    expect(within(table).getByText("Under 30").closest("tr")).toHaveTextContent("33.0%");
    expect(within(table).getByText("30 to 44").closest("tr")).toHaveTextContent("60.0%");
    expect(within(table).getByText("45 or older").closest("tr")).toHaveTextContent("Hidden: fewer than 5 people");
    expect(within(section).getByText("Gender is not held in the HR data, so it cannot be audited.")).toBeInTheDocument();
    expect(within(section).getByText(/3 people have no usable birth date and are left out/)).toBeInTheDocument();
    expect(within(section).queryByText("Review needed")).not.toBeInTheDocument();
    expect(writes()).toHaveLength(0); // the audit is read-only
  });

  it("warns, in text, when the age bands differ by more than the limit", async () => {
    openFairness({ ...active, fairness: fairness(false, ageAudit(true)) });
    const section = (await screen.findByRole("heading", { name: "Audit by age band" })).closest("section")!;
    expect(within(section).getByText("Review needed")).toBeInTheDocument();
    expect(within(section).getByText(/The age bands differ by more than 20.0 points/)).toBeInTheDocument();
    expect(within(section).getByText("Review needed: gap over 20.0 points")).toBeInTheDocument();
  });

  it("says so when the model has no test rows to compare", async () => {
    openFairness({ ...active, fairness: null });
    expect(await screen.findByText("There are no test rows to compare yet.")).toBeInTheDocument();
  });

  it("shows an error with a retry when the group check cannot load", async () => {
    renderApp(<Route path="/analytics/attrition/models" element={<AttritionModelsPage />} />, {
      at: "/analytics/attrition/models", permissions: ADMIN,
      handler: (u) => (u.pathname === "/api/v1/analytics/attrition/models" ? [active] : failure(500, "Group check is down.")),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Group check is down.");
  });

  it("shows the label even with no models, and an empty state", async () => {
    open(ADMIN, []);
    expect(await screen.findByText("No models yet")).toBeInTheDocument();
    expect(screen.getByText("Synthetic data")).toBeInTheDocument();
  });

  it("shows an error with a retry", async () => {
    open(ADMIN, failure(500, "Models are down."));
    expect(await screen.findByRole("alert")).toHaveTextContent("Models are down.");
  });

  it("shows the 403 page to an HR specialist", async () => {
    const { requested } = open(SPECIALIST);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.startsWith("/api/v1/analytics"))).toBe(false);
  });
});

describe("one person's score", () => {
  const detail = riskDetail({
    factors: [
      ...riskDetail().factors,
      { feature: "manager_span", label: "People in the manager's team", contribution: 0.05, text: "A large team raises the score a little." },
    ],
  });
  const open = (permissions: string[], handler?: Handler, at = "/analytics/attrition/11") =>
    renderApp(<Route path="/analytics/attrition/:employeeId" element={<AttritionEmployeePage />} />, {
      at, permissions,
      handler: handler ?? ((u) => (u.pathname === "/api/v1/analytics/attrition/scores/11" ? detail : null)),
    });

  it("shows the score with its band, the top three reasons only, and the human-decision and fairness notes", async () => {
    open(ADMIN);
    expect(await screen.findByRole("heading", { level: 1, name: "Ece Yildiz" })).toBeInTheDocument();
    expect(screen.getByText(/Score 42.0%/)).toBeInTheDocument();
    expect(screen.getByText("High risk")).toBeInTheDocument();
    expect(screen.getByText("Months in the company")).toBeInTheDocument();
    expect(screen.getByText("Pay compared with the grade")).toBeInTheDocument();
    expect(screen.getByText("Last review rating")).toBeInTheDocument();
    expect(screen.queryByText("People in the manager's team")).toBeNull();
    expect(screen.getByText("This is not a decision")).toBeInTheDocument();
    expect(screen.getByText(/never triggers an action/)).toBeInTheDocument();
    expect(screen.getByText(/never uses age, gender, nationality/)).toBeInTheDocument();
    expect(screen.getByText("Synthetic data")).toBeInTheDocument();
  });

  it("will not record a review without a decision or a real reason", async () => {
    open(ADMIN);
    await userEvent.click(await screen.findByRole("button", { name: "Record review" }));
    expect(await screen.findByText("Choose one of the three.")).toBeInTheDocument();
    expect(screen.getByText("Say why, in at least 10 characters.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: /I disagree/ }));
    await userEvent.type(screen.getByLabelText("Why"), "too short");
    await userEvent.click(screen.getByRole("button", { name: "Record review" }));
    expect(await screen.findByText("Say why, in at least 10 characters.")).toBeInTheDocument();
    expect(writes()).toHaveLength(0);
  });

  it("records the decision and the note", async () => {
    open(ADMIN);
    await userEvent.click(await screen.findByRole("radio", { name: /I disagree/ }));
    await userEvent.type(screen.getByLabelText("Why"), "She moved to a new team last month.");
    await userEvent.click(screen.getByRole("button", { name: "Record review" }));
    await vi.waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]).toEqual({ method: "POST", path: "/api/v1/analytics/attrition/scores/11/reviews", body: { decision: "disagree", note: "She moved to a new team last month." } });
  });

  it("shows the server's message when the review is refused", async () => {
    open(ADMIN, (u) => (u.pathname.endsWith("/reviews") ? failure(422, "The note must be 10 to 1000 characters.") : detail));
    await userEvent.click(await screen.findByRole("radio", { name: /I agree/ }));
    await userEvent.type(screen.getByLabelText("Why"), "Matches what I know of the team.");
    await userEvent.click(screen.getByRole("button", { name: "Record review" }));
    expect(await screen.findByText("The note must be 10 to 1000 characters.")).toBeInTheDocument();
  });

  it("lists earlier reviews", async () => {
    open(ADMIN, () => riskDetail({ reviews: [{ id: 1, decision: "agree", note: "Fits the exit interview themes.", reviewer_user_id: 7, model_run_id: 3, created_at: "2026-11-26T10:00:00Z" }] }));
    expect(await screen.findByText("Fits the exit interview themes.")).toBeInTheDocument();
    expect(screen.getByText(/Reviewer 7/)).toBeInTheDocument();
  });

  it("an HR specialist gets the 403 page and no score is requested", async () => {
    const { requested } = open(SPECIALIST);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(screen.queryByText("Ece Yildiz")).toBeNull();
    expect(requested.some((u) => u.pathname.includes("/attrition/scores"))).toBe(false);
  });

  it("a manager gets the 403 page and no score is requested", async () => {
    const { requested } = open(MANAGER);
    expect(await screen.findByRole("heading", { name: "Your role doesn't include this page" })).toBeInTheDocument();
    expect(requested.some((u) => u.pathname.includes("/attrition/scores"))).toBe(false);
  });

  it("shows the server's message when there is no score or no active model", async () => {
    open(ADMIN, () => failure(409, "No active model."));
    expect(await screen.findByRole("alert")).toHaveTextContent("No active model.");
    expect(screen.getByText("Synthetic data")).toBeInTheDocument();
  });

  it("refuses an address that is not a person", async () => {
    open(ADMIN, undefined, "/analytics/attrition/abc");
    expect(await screen.findByRole("alert")).toHaveTextContent("This address does not point to a person.");
  });
});
