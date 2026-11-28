import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BarChart, type BarDatum } from "./BarChart";
import { stubChartWidth } from "@/test/chartWidth";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const gaps: BarDatum[] = [
  { id: "py", label: "Python", value: 42, target: 60 },
  { id: "sql", label: "SQL", value: 55, target: 50 },
  { id: "ux", label: "Interaction design with a very long name", value: null },
];
const base = { title: "Skill share by department", summary: "Python is 18 points under target." };
const pct = (n: number) => `${n}%`;

describe("BarChart", () => {
  it("is one labelled image with title and description", () => {
    const { container } = render(<BarChart {...base} data={gaps} />);
    const svg = container.querySelector("svg[role='img']")!;
    expect(svg).toHaveAccessibleName("Skill share by department. Python is 18 points under target.");
    expect(svg.querySelector("desc")).toHaveTextContent("Python is 18 points under target.");
  });

  it("carries the same numbers as a table, with a target column when there is a target", () => {
    render(<BarChart {...base} data={gaps} format={pct} />);
    const table = screen.getByRole("table", { name: "Skill share by department" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Group", "Value", "Target"]);
    expect(within(table).getByText("42%")).toBeInTheDocument();
    expect(within(table).getByText("60%")).toBeInTheDocument();
    expect(within(table).getByText("Hidden")).toBeInTheDocument();
    expect(table.closest(".sr-only")).not.toBeNull();
  });

  it("writes the value and the target on the bar, and draws the target as a tick", () => {
    const { container } = render(<BarChart {...base} data={gaps} format={pct} />);
    const text = [...container.querySelectorAll("svg text")].map((t) => t.textContent);
    expect(text).toContain("42% (target 60%)");
    expect(text).toContain("55% (target 50%)");
    expect(container.querySelectorAll("svg rect.chart-late")).toHaveLength(2);
    expect(screen.getByText(/the tick across a bar, also written after the value/)).toBeInTheDocument();
  });

  it("leaves a hidden value without a bar and writes why", () => {
    const { container } = render(<BarChart {...base} data={gaps} />);
    expect(container.querySelectorAll("svg rect.chart-grow-x")).toHaveLength(2);
    expect([...container.querySelectorAll("svg text")].some((t) => t.textContent === "Hidden")).toBe(true);
    expect(screen.getByText(/Bars written as hidden are left out/)).toBeInTheDocument();
  });

  it("grows bars from the zero edge, to the right for positive values and to the left for negative ones", () => {
    const { container } = render(<BarChart {...base} data={[{ id: "a", label: "Gain", value: 8 }, { id: "b", label: "Loss", value: -5 }]} />);
    const bars = [...container.querySelectorAll<SVGRectElement>("rect.chart-grow-x")];
    expect(bars.map((b) => b.style.transformOrigin)).toEqual(["left center", "right center"]);
    const gain = bars[0]!;
    const loss = bars[1]!;
    const zero = Number(gain.getAttribute("x"));
    expect(Number(loss.getAttribute("x")) + Number(loss.getAttribute("width"))).toBeCloseTo(zero, 1);
    expect(container.querySelector("svg line.stroke-muted")).not.toBeNull();
  });

  it("draws no zero line when every value is positive", () => {
    const { container } = render(<BarChart {...base} data={gaps} />);
    expect(container.querySelector("svg line.stroke-muted")).toBeNull();
  });

  it("can stand its bars up, with real axis ticks and a vertical growth", () => {
    const { container } = render(<BarChart {...base} orientation="vertical" data={[{ id: "a", label: "Ops", value: 12 }, { id: "b", label: "Eng", value: 30 }]} />);
    expect(container.querySelectorAll("svg rect.chart-grow-y")).toHaveLength(2);
    const text = [...container.querySelectorAll("svg text")].map((t) => t.textContent);
    expect(text).toEqual(expect.arrayContaining(["0", "Ops", "Eng", "12", "30"]));
  });

  it("shows the empty state when every value is hidden or there are no rows", () => {
    const { unmount } = render(<BarChart {...base} data={[]} />);
    expect(screen.getByText("No data to chart yet")).toBeInTheDocument();
    unmount();
    render(<BarChart {...base} data={[{ id: "a", label: "A", value: null }]} emptyTitle="All hidden" />);
    expect(screen.getByText("All hidden")).toBeInTheDocument();
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("reads each bar in words by keyboard and by hover, with one tab stop", async () => {
    const user = userEvent.setup();
    render(<BarChart {...base} data={gaps} format={pct} />);
    const group = screen.getByRole("group", { name: /one entry per group/ });
    const rows = within(group).getAllByRole("img");
    expect(rows).toHaveLength(3);
    await user.tab();
    expect(rows[0]).toHaveFocus();
    expect(rows[0]).toHaveAccessibleName("Python: 42% (target 60%)");
    expect(screen.getByText("Python: 42% (target 60%)")).toBeInTheDocument();
    await user.keyboard("{ArrowDown}");
    expect(rows[1]).toHaveFocus();
    await user.keyboard("{ArrowDown}{ArrowDown}");
    expect(rows[2]).toHaveFocus();
    expect(rows[2]).toHaveAccessibleName("Interaction design with a very long name: Hidden");
    await user.tab();
    expect(group.contains(document.activeElement)).toBe(false);
    await user.hover(rows[1]!);
    expect(screen.getByText("SQL: 55% (target 50%)")).toBeInTheDocument();
  });

  it("keeps every label, value and focus box inside a 390 px box", () => {
    stubChartWidth(390);
    const { container } = render(<BarChart {...base} data={gaps} format={pct} />);
    const svg = container.querySelector("svg[role='img']")!;
    expect(svg.getAttribute("width")).toBe("390");
    for (const r of svg.querySelectorAll("rect")) {
      expect(Number(r.getAttribute("x")) + Number(r.getAttribute("width"))).toBeLessThanOrEqual(390.5);
      expect(Number(r.getAttribute("x"))).toBeGreaterThanOrEqual(-0.5);
    }
    for (const t of svg.querySelectorAll("text")) {
      const x = Number(t.getAttribute("x"));
      const len = (t.textContent ?? "").length * 7;
      expect(t.getAttribute("text-anchor") === "end" ? x - len : x).toBeGreaterThanOrEqual(0);
      if (t.getAttribute("text-anchor") !== "end") expect(x + len).toBeLessThanOrEqual(390 + 0.5);
    }
    // The long label is cut to fit; the full name stays in the focus label and the table.
    expect(screen.getAllByText("Interaction design with a very long name").length).toBeGreaterThanOrEqual(1);
  });
});
