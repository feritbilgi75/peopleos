import { vi } from "vitest";

/**
 * jsdom has no layout and no ResizeObserver, so a chart would always use its fallback width.
 * This makes every observed box report `width`, the way the browser does after layout.
 */
export function stubChartWidth(width: number) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private cb: (entries: { contentRect: { width: number } }[]) => void) {}
      observe() {
        this.cb([{ contentRect: { width } }]);
      }
      unobserve() {}
      disconnect() {}
    },
  );
}
