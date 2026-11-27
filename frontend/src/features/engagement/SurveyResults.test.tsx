import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import { Route } from "react-router";
import { SurveyResultsPage } from "@/features/engagement/SurveysPage";
import { renderApp } from "@/test/render";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const survey = (status: "open" | "closed") => ({
  id: 3, title: "Pulse check", description: "", anonymous: true, status, audience: "Everyone",
  questions: [], responded: false, responses: null, opened_at: "2026-11-01T09:00:00Z", closed_at: null,
});
const hidden = (label: string) => ({ label, responses: null, suppressed: true, questions: [] });
const visible = (label: string, responses: number) => ({
  label, responses, suppressed: false,
  questions: [{ question_id: 1, prompt: "I feel supported", kind: "scale", responses, average: 4.1, distribution: { "1": 0, "2": 0, "3": 1, "4": 3, "5": responses - 4 } }],
});
const results = (status: "open" | "closed", overall: unknown, departments: unknown[] = []) => ({
  survey: survey(status), min_group_size: 5, overall, departments,
});

const show = (permissions: string[], body: unknown) =>
  renderApp(<Route path="/surveys/:id/results" element={<SurveyResultsPage />} />, { at: "/surveys/3/results", permissions, handler: () => body });

describe("survey results for a manager", () => {
  it("while the survey is open, says results come after it closes, not that the group is too small", async () => {
    show(["engagement:report"], results("open", hidden("Engineering")));
    const note = await screen.findByText("Results appear after the survey closes");
    expect(note).toBeInTheDocument();
    expect(note).toHaveClass("enter");
    expect(screen.queryByText(/fewer than 5 responses$/)).toBeNull();
  });

  it("after it closes, a department under the threshold still reads as too small", async () => {
    show(["engagement:report"], results("closed", hidden("Engineering")));
    expect(await screen.findByText("Hidden: fewer than 5 responses")).toBeInTheDocument();
    expect(screen.queryByText("Results appear after the survey closes")).toBeNull();
  });
});

describe("survey results for People", () => {
  it("an open survey with too few answers is not blamed on the survey being open", async () => {
    show(["engagement:manage", "engagement:report"], results("open", hidden("Everyone")));
    expect(await screen.findByText("Hidden: fewer than 5 responses")).toBeInTheDocument();
    expect(screen.queryByText("Results appear after the survey closes")).toBeNull();
  });

  it("the pooled group is named and explained, with its response count", async () => {
    show(["engagement:manage", "engagement:report"], results("closed", visible("Everyone", 13), [visible("Engineering", 6), visible("Other departments", 7)]));
    const label = await screen.findByText("Other departments");
    expect(label.closest("div")).toHaveTextContent("7 responses");
    const note = screen.getByText("Departments with fewer than 5 responses are counted together here so none can be picked out.");
    expect(note).toHaveClass("enter");
    expect(screen.getAllByText(/Departments with fewer than 5 responses are counted together/)).toHaveLength(1);
  });
});
