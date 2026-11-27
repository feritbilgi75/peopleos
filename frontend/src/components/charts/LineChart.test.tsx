import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { LineChart, type LineSeries } from "./LineChart";
import { stubChartWidth } from "@/test/chartWidth";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const categories = ["Jan", "Feb", "Mar", "Apr", "May"];
const headcount: LineSeries = { id: "hc", label: "Headcount", values: [240, 242, 245, 247, 250] };
const base = { title: "Headcount, five months", summary: "Headcount rose from 240 to 250.", categories };

describe("LineChart", () => {
  it("is one labelled image with a title and a description", () => {
    const { container } = render(<LineChart {...base} series={[headcount]} />);
    const svg = container.querySelector("svg[role='img']")!;
    expect(svg).toHaveAccessibleName("Headcount, five months. Headcount rose from 240 to 250.");
    expect(svg.querySelector("title")).toHaveTextContent("Headcount, five months");
    expect(svg.querySelector("desc")).toHaveTextContent("Headcount rose from 240 to 250.");
  });

  it("always carries the same numbers as a table for screen readers", () => {
    render(<LineChart {...base} series={[headcount, { id: "t", label: "Target", values: [250, 250, 250, 250, 250] }]} />);
    const table = screen.getByRole("table", { name: "Headcount, five months" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Period", "Headcount", "Target"]);
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(6);
    expect(rows[1]).toHaveTextContent("Jan240250");
    expect(table.closest(".sr-only")).not.toBeNull();
  });

  it("shows the empty state, not an empty frame, when there is nothing to draw", () => {
    render(<LineChart {...base} categories={[]} series={[{ ...headcount, values: [] }]} emptyText="Nothing yet." />);
    expect(screen.getByText("No data to chart yet")).toBeInTheDocument();
    expect(screen.getByText("Nothing yet.")).toBeInTheDocument();
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("treats a series of only hidden values as empty", () => {
    render(<LineChart {...base} series={[{ ...headcount, values: [null, null, null, null, null] }]} />);
    expect(screen.getByText("No data to chart yet")).toBeInTheDocument();
  });

  it("leaves a real gap for a hidden value and says so in words", () => {
    const { container } = render(<LineChart {...base} series={[{ ...headcount, values: [240, 242, null, 247, 250] }]} />);
    const line = container.querySelector("path.chart-draw")!;
    expect(line.getAttribute("d")!.match(/M/g)).toHaveLength(2);
    expect(screen.getByText(/Gaps in a line are values that are hidden/)).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("Hidden")).toBeInTheDocument();
  });

  it("draws a forecast as a dashed line in a labelled zone, and marks forecast rows in words", () => {
    const { container } = render(
      <LineChart {...base} forecastFrom={3} series={[{ ...headcount, low: [240, 242, 245, 245, 246], high: [240, 242, 245, 249, 254] }]} />,
    );
    expect(container.querySelector("path[stroke-dasharray]")).not.toBeNull();
    expect(screen.getAllByText("Forecast").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Range")).toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getByText("Apr (forecast)")).toBeInTheDocument();
    expect(within(table).getByText("Mar")).toBeInTheDocument();
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toContain("Headcount, range from");
  });

  it("draws the range as a band that fades in, only when the data has one", () => {
    const withBand = render(<LineChart {...base} series={[{ ...headcount, low: [239, 241, 244, 245, 246], high: [241, 243, 246, 249, 254] }]} />);
    expect(withBand.container.querySelectorAll("path.chart-fade[fill-opacity]")).toHaveLength(1);
    cleanup();
    const without = render(<LineChart {...base} series={[headcount]} />);
    expect(without.container.querySelectorAll("path[fill-opacity]")).toHaveLength(0);
  });

  it("labels each line at its end with text, not only with colour", () => {
    stubChartWidth(800);
    const { container } = render(<LineChart {...base} series={[headcount, { id: "t", label: "Target", values: [250, 250, 250, 250, 250] }]} />);
    const labels = [...container.querySelectorAll("svg text")].map((t) => t.textContent);
    expect(labels).toContain("Headcount");
    expect(labels).toContain("Target");
    // Different marker shapes as well: a circle and a square.
    expect(container.querySelector("svg circle")).not.toBeNull();
    expect(container.querySelector("svg rect.fill-success")).not.toBeNull();
  });

  it("puts the axis ticks in as real text", () => {
    const { container } = render(<LineChart {...base} series={[headcount]} />);
    const text = [...container.querySelectorAll("svg text")].map((t) => t.textContent);
    expect(text).toEqual(expect.arrayContaining(["Jan", "May", "240", "250"]));
  });

  it("is reachable with the keyboard, one tab stop, arrow keys between points, and reads the value in words", async () => {
    const user = userEvent.setup();
    render(<LineChart {...base} series={[headcount]} />);
    const group = screen.getByRole("group", { name: /Headcount, five months: values by period/ });
    const points = within(group).getAllByRole("img");
    expect(points).toHaveLength(5);
    expect(points.filter((p) => p.tabIndex === 0)).toHaveLength(1);

    await user.tab();
    expect(points[0]).toHaveFocus();
    expect(points[0]).toHaveAccessibleName("Jan: Headcount 240");
    expect(screen.getByText("Jan: Headcount 240")).toBeInTheDocument();

    await user.keyboard("{ArrowRight}{ArrowRight}");
    expect(points[2]).toHaveFocus();
    expect(screen.getByText("Mar: Headcount 245")).toBeInTheDocument();
    await user.keyboard("{End}");
    expect(points[4]).toHaveFocus();
    await user.keyboard("{Home}");
    expect(points[0]).toHaveFocus();
    // One Tab leaves the chart instead of walking through every point.
    await user.tab();
    expect(group.contains(document.activeElement)).toBe(false);
  });

  it("reads a hovered point the same way", async () => {
    const user = userEvent.setup();
    render(<LineChart {...base} series={[headcount]} />);
    await user.hover(screen.getByRole("img", { name: "Apr: Headcount 247" }));
    expect(screen.getByText("Apr: Headcount 247")).toBeInTheDocument();
    await user.unhover(screen.getByRole("img", { name: "Apr: Headcount 247" }));
    expect(screen.getByText(/Hover, tap or use the arrow keys/)).toBeInTheDocument();
  });

  it("uses the formatter for ticks, values and the table", () => {
    render(<LineChart {...base} series={[headcount]} format={(n) => `${n} people`} />);
    expect(screen.getByRole("img", { name: "Jan: Headcount 240 people" })).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("240 people")).toBeInTheDocument();
  });

  it("lays itself out at the measured width, so nothing spills out of a 390 px box", () => {
    // jsdom cannot lay out a page, so the measurement is stubbed; what is tested is that the
    // drawing is computed from it and every coordinate stays inside the box.
    stubChartWidth(390);
    const { container } = render(
      <LineChart {...base} forecastFrom={3} series={[headcount, { id: "t", label: "A long series name", values: [250, 251, 252, 253, 254], low: [249, 250, 250, 250, 250], high: [251, 252, 254, 256, 258] }]} />,
    );
    const svg = container.querySelector("svg[role='img']")!;
    expect(svg.getAttribute("width")).toBe("390");
    expect(svg.getAttribute("viewBox")).toBe("0 0 390 220");
    expect(svg).toHaveClass("max-w-full");
    for (const t of svg.querySelectorAll("text")) {
      const x = Number(t.getAttribute("x"));
      const anchor = t.getAttribute("text-anchor");
      const half = anchor === "middle" ? ((t.textContent ?? "").length * 7) / 2 : anchor === "end" ? (t.textContent ?? "").length * 7 : 0;
      const left = anchor === "start" || anchor === null ? x : x - half;
      expect(left).toBeGreaterThanOrEqual(0);
      expect(anchor === "start" || anchor === null ? x + (t.textContent ?? "").length * 7 : x + (anchor === "middle" ? half : 0)).toBeLessThanOrEqual(390);
    }
    const overlay = screen.getByRole("group", { name: /values by period/ });
    for (const el of within(overlay).getAllByRole("img")) {
      const left = parseFloat(el.style.left);
      expect(left).toBeGreaterThanOrEqual(0);
      expect(left + parseFloat(el.style.width)).toBeLessThanOrEqual(390.5);
    }
    // Narrow boxes drop end labels (the legend names each line instead).
    expect([...svg.querySelectorAll("text")].some((t) => t.textContent === "A long series name")).toBe(false);
    expect(container.querySelector("ul")).toHaveTextContent("A long series name");
  });

  it("gives every line a legend entry with its own marker, even on a phone", () => {
    stubChartWidth(390);
    const { container } = render(<LineChart {...base} series={[headcount, { id: "t", label: "Target", values: [250, 250, 250, 250, 250] }]} />);
    const items = container.querySelectorAll("ul li");
    expect(items).toHaveLength(2);
    expect(items[0]!.querySelector("circle")).not.toBeNull();
    expect(items[1]!.querySelector("rect")).not.toBeNull();
  });
});
