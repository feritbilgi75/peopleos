import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StackedBar, type StackedRow, type StackedSegment } from "./StackedBar";
import { stubChartWidth } from "@/test/chartWidth";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const segments: StackedSegment[] = [
  { id: "ready", label: "Ready" },
  { id: "dev", label: "Ready with development" },
  { id: "rest", label: "Not yet" },
];
const rows: StackedRow[] = [
  { id: "a", label: "Data analyst", values: [6, 3, 1] },
  { id: "b", label: "Team lead", values: [2, 2, 6] },
  { id: "c", label: "Security engineer", values: null },
];
const base = { title: "Role coverage", summary: "Data analyst is best covered.", segments, rows };

describe("StackedBar", () => {
  it("writes every value as text, with shares, so the bar is never the only carrier", () => {
    render(<StackedBar {...base} />);
    expect(screen.getByText("Ready 6 (60%) · Ready with development 3 (30%) · Not yet 1 (10%)")).toBeInTheDocument();
    expect(screen.getByText("Security engineer", { selector: "p" }).nextElementSibling).toHaveTextContent("Hidden");
  });

  it("carries the same numbers as a table with a total", () => {
    render(<StackedBar {...base} />);
    const table = screen.getByRole("table", { name: "Role coverage" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Group", "Ready", "Ready with development", "Not yet", "Total"]);
    const analyst = within(table).getAllByRole("row")[1]!;
    expect(analyst).toHaveTextContent("Data analyst6" + "3" + "1" + "10");
    expect(table.closest(".sr-only")).not.toBeNull();
  });

  it("gives each segment its own fill pattern and names it in a legend", () => {
    const { container } = render(<StackedBar {...base} />);
    const legend = container.querySelector("ul")!;
    expect(within(legend as HTMLElement).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Ready", "Ready with development", "Not yet"]);
    const rects = container.querySelectorAll("svg[aria-hidden] rect.chart-grow-x");
    expect(rects).toHaveLength(6);
    const fills = [...rects].slice(0, 3).map((r) => r.getAttribute("fill") ?? r.getAttribute("class"));
    expect(new Set(fills).size).toBe(3);
    expect(container.querySelector("pattern")).not.toBeNull();
  });

  it("fills the width when normalised and shares one scale when not", () => {
    const { container, rerender } = render(<StackedBar {...base} />);
    const width = (i: number) => [...container.querySelectorAll("rect.chart-grow-x")].slice(i * 3, i * 3 + 3).reduce((s, r) => s + Number(r.getAttribute("width")), 0);
    expect(width(0)).toBeCloseTo(640, 0);
    expect(width(1)).toBeCloseTo(640, 0);
    rerender(<StackedBar {...base} rows={[{ id: "a", label: "Small", values: [1, 1, 0] }, { id: "b", label: "Big", values: [4, 4, 2] }]} normalize={false} />);
    expect(width(0)).toBeCloseTo(128, 0);
    expect(width(1)).toBeCloseTo(640, 0);
  });

  it("shows the empty state when there is nothing to stack", () => {
    const { unmount } = render(<StackedBar {...base} rows={[]} emptyText="No roles yet." />);
    expect(screen.getByText("No roles yet.")).toBeInTheDocument();
    unmount();
    render(<StackedBar {...base} rows={[{ id: "c", label: "Security engineer", values: null }]} />);
    expect(screen.getByText("No data to chart yet")).toBeInTheDocument();
  });

  it("is reachable with the keyboard: one tab stop, arrows between rows, the row read in words", async () => {
    const user = userEvent.setup();
    render(<StackedBar {...base} />);
    const group = screen.getByRole("group", { name: /Role coverage: one entry per group/ });
    const items = within(group).getAllByRole("img");
    expect(items).toHaveLength(3);
    await user.tab();
    expect(items[0]).toHaveFocus();
    expect(items[0]).toHaveAccessibleName("Data analyst: Ready 6 (60%); Ready with development 3 (30%); Not yet 1 (10%)");
    await user.keyboard("{ArrowDown}");
    expect(items[1]).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(items[2]).toHaveAccessibleName("Security engineer: Hidden");
    await user.tab();
    expect(group.contains(document.activeElement)).toBe(false);
  });

  it("measures the bar width from its box, so a phone gets a 390 px bar", () => {
    stubChartWidth(390);
    const { container } = render(<StackedBar {...base} />);
    const svg = container.querySelector("svg[aria-hidden]")!;
    expect(svg.getAttribute("width")).toBe("390");
    expect(svg.getAttribute("viewBox")).toBe("0 0 390 14");
    const total = [...container.querySelectorAll("rect.chart-grow-x")].slice(0, 3).reduce((s, r) => s + Number(r.getAttribute("width")), 0);
    expect(total).toBeCloseTo(390, 0);
  });
});
