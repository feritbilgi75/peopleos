import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@/services/api";
import { BarChart } from "./BarChart";
import { ChartFigure } from "./ChartFigure";
import { LineChart } from "./LineChart";
import { StackedBar } from "./StackedBar";

afterEach(cleanup);

const line = (
  <LineChart title="Headcount" summary="Headcount rose from 240 to 250." categories={["Jan", "Feb", "Mar"]} series={[{ id: "h", label: "Headcount", values: [240, null, 250] }]} />
);

describe("ChartFigure", () => {
  it("is a figure with a caption and a one-sentence summary, and the chart does not read the summary twice", () => {
    const { container } = render(<ChartFigure caption="Headcount, last 3 months" summary="Headcount rose from 240 to 250.">{line}</ChartFigure>);
    const figure = screen.getByRole("figure");
    expect(within(figure).getByText("Headcount, last 3 months")).toBeInTheDocument();
    expect(within(figure).getByText("Headcount rose from 240 to 250.")).toBeInTheDocument();
    expect(figure).toHaveAccessibleName("Headcount, last 3 months");
    expect(figure).toHaveAccessibleDescription("Headcount rose from 240 to 250.");
    const svg = container.querySelector("svg[role='img']")!;
    expect(svg.querySelector("desc")).toBeNull();
    expect(svg).toHaveAccessibleName("Headcount");
  });

  it("swaps the picture for a visible table with the same numbers, and back", async () => {
    const user = userEvent.setup();
    const { container } = render(<ChartFigure caption="Headcount" summary="s">{line}</ChartFigure>);
    const toggle = screen.getByRole("button", { name: "Show as table" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(container.querySelector("svg[role='img']")).not.toBeNull();
    expect(screen.getByRole("table").closest(".sr-only")).not.toBeNull();

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(container.querySelector("svg[role='img']")).toBeNull();
    const table = screen.getByRole("table");
    expect(table.closest(".sr-only")).toBeNull();
    expect(within(table).getByText("240")).toBeInTheDocument();
    expect(within(table).getByText("Hidden")).toBeInTheDocument();
    expect(within(table).getByText("250")).toBeInTheDocument();

    await user.click(toggle);
    expect(container.querySelector("svg[role='img']")).not.toBeNull();
  });

  it("works the same for bars and stacked bars", async () => {
    const user = userEvent.setup();
    render(
      <ChartFigure caption="Departments" summary="s">
        <BarChart title="Departments" summary="s" data={[{ id: "a", label: "Ops", value: 3 }]} />
        <StackedBar title="Coverage" summary="s" segments={[{ id: "r", label: "Ready" }]} rows={[{ id: "a", label: "Analyst", values: [4] }]} />
      </ChartFigure>,
    );
    expect(screen.getAllByRole("img").length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: "Show as table" }));
    expect(screen.queryAllByRole("img")).toHaveLength(0);
    expect(screen.getAllByRole("table").every((t) => t.closest(".sr-only") === null)).toBe(true);
  });

  it("shows the note under the chart, for the formula in plain words", () => {
    render(<ChartFigure caption="c" summary="s" note="Turnover is leavers divided by average headcount.">{line}</ChartFigure>);
    expect(screen.getByText("Turnover is leavers divided by average headcount.")).toBeInTheDocument();
  });

  it("shows a loading state, announced, with no chart and no toggle", () => {
    render(<ChartFigure caption="Headcount" summary="s" loading>{line}</ChartFigure>);
    expect(screen.getByRole("status")).toHaveTextContent("Loading Headcount");
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.queryByRole("button", { name: "Show as table" })).toBeNull();
  });

  it("shows the shared error state with a retry, and no chart", async () => {
    const user = userEvent.setup();
    const retry = vi.fn();
    render(<ChartFigure caption="Headcount" summary="s" error={new ApiError(500, "boom", "The server is unhappy.")} onRetry={retry}>{line}</ChartFigure>);
    expect(screen.getByRole("alert")).toHaveTextContent("The server is unhappy.");
    expect(screen.queryByRole("img")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("lets a chart show its own empty state inside the figure", () => {
    render(<ChartFigure caption="Headcount" summary="s"><LineChart title="t" summary="s" categories={[]} series={[]} emptyText="Not enough history yet." /></ChartFigure>);
    expect(screen.getByText("No data to chart yet")).toBeInTheDocument();
    expect(screen.getByText("Not enough history yet.")).toBeInTheDocument();
  });
});
