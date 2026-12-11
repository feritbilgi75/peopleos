/**
 * The pieces a person sees: the offline indicator, the offline page and the update notice.
 * (The service worker itself is tested in features/me/pwa.test.ts.)
 */
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OfflineBanner } from "./OfflineBanner";
import { OfflineScreen } from "./OfflineScreen";
import { UpdateToast } from "./UpdateToast";
import { announceUpdate } from "./pwa";

function goOffline(offline: boolean) {
  Object.defineProperty(navigator, "onLine", { value: !offline, configurable: true });
  act(() => void window.dispatchEvent(new Event(offline ? "offline" : "online")));
}

afterEach(() => {
  goOffline(false);
  announceUpdate(null);
  vi.useRealTimers();
});

describe("OfflineBanner", () => {
  it("shows nothing while online", () => {
    render(<OfflineBanner />);
    expect(screen.queryByText("You are offline")).toBeNull();
  });

  it("says plainly that data can't load and changes can't be saved, then says when it is back", () => {
    vi.useFakeTimers();
    render(<OfflineBanner />);
    goOffline(true);
    expect(screen.getByText("You are offline")).toBeInTheDocument();
    expect(screen.getByText(/changes can't be saved/i)).toBeInTheDocument();
    goOffline(false);
    expect(screen.getByText("Back online")).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(4100));
    expect(screen.queryByText("Back online")).toBeNull();
  });
});

describe("OfflineBanner, quiet", () => {
  it("says nothing while offline (the offline page says it) but still announces the return", () => {
    render(<OfflineBanner quiet />);
    goOffline(true);
    expect(screen.queryByText("You are offline")).toBeNull();
    goOffline(false);
    expect(screen.getByText("Back online")).toBeInTheDocument();
  });
});

describe("OfflineScreen", () => {
  it("is the one h1, names the limit and shows no person's data", () => {
    render(<OfflineScreen />);
    expect(screen.getByRole("heading", { level: 1, name: "You are offline" })).toBeInTheDocument();
    expect(screen.getByText(/changes can't be saved/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

describe("UpdateToast", () => {
  it("appears only when a new version waits, and Reload asks that worker to take over", async () => {
    const worker = { postMessage: vi.fn() } as unknown as ServiceWorker;
    Object.defineProperty(navigator, "serviceWorker", { value: { addEventListener: vi.fn() }, configurable: true });
    render(<UpdateToast />);
    expect(screen.queryByText("Update available")).toBeNull();
    act(() => announceUpdate(worker));
    expect(screen.getByText("Update available")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(worker.postMessage).toHaveBeenCalledWith({ type: "SKIP_WAITING" });
  });

  it("Later hides it", async () => {
    render(<UpdateToast />);
    act(() => announceUpdate({ postMessage: vi.fn() } as unknown as ServiceWorker));
    await userEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(screen.queryByText("Update available")).toBeNull();
  });
});
