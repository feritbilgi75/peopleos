import { describe, expect, it } from "vitest";
import { bandPath, linePath, linear, niceTicks, spreadLabels, truncate } from "./scale";

describe("niceTicks", () => {
  it("covers the data with round steps", () => {
    const t = niceTicks(237, 251, 5);
    expect(t.ticks[0]).toBeLessThanOrEqual(237);
    expect(t.ticks.at(-1)).toBeGreaterThanOrEqual(251);
    const steps = new Set(t.ticks.slice(1).map((v, i) => v - t.ticks[i]!));
    expect(steps.size).toBe(1);
    expect([1, 2, 5, 10, 20, 50]).toContain([...steps][0]);
  });

  it("opens a flat series into a range instead of dividing by zero", () => {
    const t = niceTicks(5, 5);
    expect(t.min).toBeLessThan(5);
    expect(t.max).toBeGreaterThan(5);
  });

  it("avoids floating point noise in ticks", () => {
    expect(niceTicks(0, 0.7, 5).ticks).toEqual([0, 0.2, 0.4, 0.6, 0.8]);
  });
});

describe("paths", () => {
  it("breaks the line at a hidden point", () => {
    expect(linePath([{ x: 0, y: 1 }, null, { x: 2, y: 3 }, { x: 3, y: 4 }])).toBe("M0 1M2 3L3 4");
  });

  it("closes one band per run where both edges exist", () => {
    const hi = [{ x: 0, y: 0 }, { x: 1, y: 0 }, null, { x: 3, y: 0 }, { x: 4, y: 0 }];
    const lo = [{ x: 0, y: 2 }, { x: 1, y: 2 }, { x: 2, y: 2 }, { x: 3, y: 2 }, { x: 4, y: 2 }];
    expect(bandPath(hi, lo).match(/Z/g)).toHaveLength(2);
    expect(bandPath([null, null], [null, null])).toBe("");
  });
});

describe("helpers", () => {
  it("maps a domain onto a range, and the middle for a flat domain", () => {
    expect(linear(0, 10, 100, 0)(5)).toBe(50);
    expect(linear(3, 3, 0, 10)(3)).toBe(5);
  });

  it("spreads overlapping labels apart and keeps them inside the box", () => {
    const out = spreadLabels([50, 51, 52], 15, 0, 100);
    expect(out[1]! - out[0]!).toBeGreaterThanOrEqual(15);
    expect(out[2]! - out[1]!).toBeGreaterThanOrEqual(15);
    const edge = spreadLabels([99, 100], 15, 0, 100);
    expect(Math.max(...edge)).toBeLessThanOrEqual(100);
    expect(edge[1]! - edge[0]!).toBeGreaterThanOrEqual(15);
  });

  it("cuts long text with an ellipsis", () => {
    expect(truncate("Engineering", 6)).toBe("Engin…");
    expect(truncate("Ops", 6)).toBe("Ops");
  });
});
