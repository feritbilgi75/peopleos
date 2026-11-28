import { describe, expect, it } from "vitest";
import {
  SIGNED_DAYS,
  currentWeekKey,
  formatDays,
  formatMinutes,
  isoWeekOf,
  mondayOf,
  shiftWeek,
  weekKey,
  weekLabel,
} from "./weeks";

const utc = (y: number, m: number, d: number) => new Date(Date.UTC(y, m - 1, d));

describe("ISO weeks", () => {
  it("finds the week of a date, including the year edges", () => {
    expect(isoWeekOf(utc(2026, 11, 24))).toEqual({ year: 2026, week: 48 });
    expect(isoWeekOf(utc(2026, 1, 1))).toEqual({ year: 2026, week: 1 });
    expect(isoWeekOf(utc(2027, 1, 1))).toEqual({ year: 2026, week: 53 });
    expect(isoWeekOf(utc(2024, 12, 30))).toEqual({ year: 2025, week: 1 });
    expect(isoWeekOf(utc(2026, 11, 29))).toEqual({ year: 2026, week: 48 }); // Sunday
    expect(isoWeekOf(utc(2026, 11, 30))).toEqual({ year: 2026, week: 49 }); // Monday
  });

  it("builds keys the server accepts and reads them back", () => {
    expect(weekKey(2026, 5)).toBe("2026-W05");
    expect(currentWeekKey(utc(2026, 11, 24))).toBe("2026-W48");
    expect(mondayOf("2026-W48").toISOString().slice(0, 10)).toBe("2026-11-23");
    expect(mondayOf("2026-W01").toISOString().slice(0, 10)).toBe("2025-12-29");
  });

  it("moves between weeks across the new year", () => {
    expect(shiftWeek("2026-W48", 1)).toBe("2026-W49");
    expect(shiftWeek("2026-W53", 1)).toBe("2027-W01");
    expect(shiftWeek("2026-W01", -1)).toBe("2025-W52");
    expect(shiftWeek("2026-W48", 0)).toBe("2026-W48");
  });

  it("labels a week by its Monday to Sunday", () => {
    expect(weekLabel("2026-W48")).toBe("23 – 29 Nov 2026");
    expect(weekLabel("2026-W44")).toBe("26 Oct – 1 Nov 2026");
  });
});

describe("durations and days", () => {
  it("writes minutes the way people say them", () => {
    expect(formatMinutes(0)).toBe("0 min");
    expect(formatMinutes(45)).toBe("45 min");
    expect(formatMinutes(60)).toBe("1 h");
    expect(formatMinutes(564)).toBe("9 h 24 min");
    expect(formatMinutes(2820)).toBe("47 h");
  });

  it("writes leave days with a sign and no needless decimals", () => {
    expect(formatDays("3.0")).toBe("3");
    expect(formatDays("2.5")).toBe("2.5");
    expect(SIGNED_DAYS("-2.0")).toBe("−2");
    expect(SIGNED_DAYS("14.0")).toBe("+14");
    expect(SIGNED_DAYS("0")).toBe("0");
  });
});
