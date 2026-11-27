import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router";
import { TalentPage } from "@/features/talent/TalentPage";
import { renderApp } from "@/test/render";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// renderApp answers /me as "Test User"; created_by is a display name in the API.
const rec = (id: number, created_by: string, status = "proposed") => ({
  id, kind: "role_match", status, created_by, created_at: "2026-11-20T09:00:00Z",
  reviewed_by: null, reviewed_at: null, review_note: null,
  analysis: { employee_id: id, employee_name: `Person ${id}`, job_title: "Engineer", role_key: "r", role_title: "Role", score: 80, breakdown: [], courses: [], explanation: "" },
});

async function openRecommendations(list: unknown[]) {
  renderApp(<Route path="/" element={<TalentPage />} />, {
    permissions: ["talent:read"],
    handler: (url) => (url.pathname === "/api/v1/decision/recommendations" ? list : []),
  });
  await userEvent.click(await screen.findByRole("tab", { name: "Recommendations" }));
}

describe("recommendations on the Talent page", () => {
  it("does not offer Review on your own proposal, and says who has to decide", async () => {
    await openRecommendations([rec(1, "Test User"), rec(2, "Someone Else")]);
    const note = await screen.findByText("Another reviewer must decide");
    expect(note).toHaveClass("enter");
    expect(screen.getAllByRole("button", { name: "Review" })).toHaveLength(1);
    expect(note.closest("li")).toHaveTextContent("Person 1 for Role");
    expect(note.closest("li")?.querySelector("button")).toBeNull();
  });

  it("still offers Review on a proposal somebody else made", async () => {
    await openRecommendations([rec(2, "Someone Else")]);
    expect(await screen.findByRole("button", { name: "Review" })).toBeInTheDocument();
    expect(screen.queryByText("Another reviewer must decide")).toBeNull();
  });

  it("shows no note on your own proposal once it has been reviewed", async () => {
    await openRecommendations([rec(3, "Test User", "accepted")]);
    await screen.findByText(/Person 3 for Role/);
    expect(screen.queryByText("Another reviewer must decide")).toBeNull();
  });
});
