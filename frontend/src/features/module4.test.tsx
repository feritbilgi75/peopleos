import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { ScoreBreakdown } from "@/features/growth/ScoreBreakdown";
import { formatFieldValue, relative } from "@/features/requests/labels";
import { newIdempotencyKey } from "@/lib/id";
import type { Analysis } from "@/services/api";

const analysis: Analysis = {
  employee_id: 1,
  employee_name: "Ayla Demir",
  job_title: "Software Engineer",
  role_key: "senior_software_engineer",
  role_title: "Senior software engineer",
  score: 75,
  explanation: "Score 75 of 100 from 2 weighted skills.",
  breakdown: [
    { skill_key: "python", skill_name: "Python", required: 4, actual: 2, weight: 5, max_points: 62.5, points: 31.3, gap: 2 },
    { skill_key: "sql", skill_name: "SQL", required: 4, actual: 5, weight: 3, max_points: 37.5, points: 37.5, gap: 0 },
  ],
  courses: [{ course_key: "py-201", title: "Python for production services", hours: 16, target_level: 4, skill_key: "python", skill_name: "Python", gap: 2 }],
};

describe("decision support breakdown (FR-DECISION-001, 002)", () => {
  it("shows the points per skill, marks gaps and links training to the gap", () => {
    render(<ScoreBreakdown a={analysis} />);
    expect(screen.getByText("75.0")).toBeInTheDocument();
    expect(screen.getByText("2 below")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Level 2 of 5, 4 required" })).toBeInTheDocument();
    expect(screen.getByText(/closes the python gap of 2/)).toBeInTheDocument();
    expect(screen.getByText(/personal details are never inputs/)).toBeInTheDocument();
  });
});

describe("request formatting", () => {
  it("formats dates, choices and missing values", () => {
    expect(formatFieldValue("date", "2026-12-07")).toBe("7 Dec 2026");
    expect(formatFieldValue("select", "annual", ["annual", "sick"])).toBe("Annual");
    expect(formatFieldValue("text", "")).toBe("Not given");
  });

  it("describes elapsed time in words", () => {
    const now = Date.parse("2026-11-24T12:00:00Z");
    expect(relative("2026-11-24T11:59:45Z", now)).toBe("just now");
    expect(relative("2026-11-24T11:30:00Z", now)).toBe("30 min ago");
    expect(relative("2026-11-23T12:00:00Z", now)).toBe("yesterday");
  });

  it("creates distinct idempotency keys", () => {
    const a = newIdempotencyKey();
    expect(a).toMatch(/^[0-9a-f]{32}$/);
    expect(newIdempotencyKey()).not.toBe(a);
  });
});
