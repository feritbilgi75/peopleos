import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Sparkline } from "./Sparkline";

afterEach(cleanup);

describe("Sparkline", () => {
  it("is hidden from assistive technology: the row text carries the value", () => {
    const { container } = render(
      <p>
        Headcount 250 <Sparkline values={[240, 244, 247, 250]} />
      </p>,
    );
    const svg = container.querySelector("svg")!;
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).toHaveAttribute("focusable", "false");
    expect(screen.queryByRole("img")).toBeNull();
    expect(container).toHaveTextContent("Headcount 250");
  });

  it("draws only what it is given: one point per value, ending on the last one", () => {
    const { container } = render(<Sparkline values={[1, 2, 3, 4]} width={100} height={20} />);
    const d = container.querySelector("path")!.getAttribute("d")!;
    expect(d.match(/[ML]/g)).toHaveLength(4);
    const dot = container.querySelector("circle")!;
    expect(Number(dot.getAttribute("cx"))).toBe(96);
    expect(Number(dot.getAttribute("cy"))).toBe(4);
  });

  it("leaves a gap for a hidden value", () => {
    const { container } = render(<Sparkline values={[1, 2, null, 4, 5]} />);
    expect(container.querySelector("path")!.getAttribute("d")!.match(/M/g)).toHaveLength(2);
  });

  it("draws a flat series as a flat line in the middle", () => {
    const { container } = render(<Sparkline values={[7, 7, 7]} height={28} />);
    const ys = [...container.querySelector("path")!.getAttribute("d")!.matchAll(/[ML][\d.]+ ([\d.]+)/g)].map((m) => m[1]);
    expect(new Set(ys)).toEqual(new Set(["14"]));
  });

  it("keeps its box when there is too little to draw, so list rows still line up", () => {
    const { container } = render(<Sparkline values={[null, 5, null]} width={80} height={24} />);
    expect(container.querySelector("svg")).toBeNull();
    const box = container.querySelector("span")!;
    expect(box).toHaveAttribute("aria-hidden", "true");
    expect(box).toHaveStyle({ width: "80px", height: "24px" });
  });

  it("stays inside its box", () => {
    const { container } = render(<Sparkline values={[3, 9, 1, 8]} width={96} height={28} />);
    for (const m of container.querySelector("path")!.getAttribute("d")!.matchAll(/[ML]([\d.]+) ([\d.]+)/g)) {
      expect(Number(m[1])).toBeGreaterThanOrEqual(0);
      expect(Number(m[1])).toBeLessThanOrEqual(96);
      expect(Number(m[2])).toBeGreaterThanOrEqual(0);
      expect(Number(m[2])).toBeLessThanOrEqual(28);
    }
  });
});
