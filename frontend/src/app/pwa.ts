/**
 * Web app plumbing (FR-ESS-008): service worker registration, the "update available" signal and
 * the online/offline signal. The worker itself is public/sw.js; it keeps the app shell only and
 * never an API answer.
 */
import { useSyncExternalStore } from "react";

/** The worker is registered in the production build only: a dev server must never be cached. */
export function registerServiceWorker(): void {
  if (!import.meta.env.PROD || !("serviceWorker" in navigator)) return;
  const start = () => {
    navigator.serviceWorker
      .register("/sw.js", { scope: "/", updateViaCache: "none" })
      .then(watchForUpdates)
      // No worker is not a failure of the app: it simply opens online only.
      .catch(() => undefined);
  };
  if (document.readyState === "complete") start();
  else window.addEventListener("load", start, { once: true });
}

// ---- update available ------------------------------------------------------------------------

let waiting: ServiceWorker | null = null;
const updateListeners = new Set<() => void>();

/** A new worker is installed and waiting. Exported for the unit test. */
export function announceUpdate(worker: ServiceWorker | null): void {
  waiting = worker;
  updateListeners.forEach((l) => l());
}

function watchForUpdates(reg: ServiceWorkerRegistration): void {
  // Only an update counts: on a first visit there is no controller and nothing to ask about.
  if (reg.waiting && navigator.serviceWorker.controller) announceUpdate(reg.waiting);
  reg.addEventListener("updatefound", () => {
    const next = reg.installing;
    next?.addEventListener("statechange", () => {
      if (next.state === "installed" && navigator.serviceWorker.controller) announceUpdate(next);
    });
  });
  // Look for a new build when the person comes back to the app, not on a timer.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") reg.update().catch(() => undefined);
  });
}

/** The person chose "Reload": the waiting worker takes over, then the page reloads once. */
export function applyUpdate(): void {
  if (!waiting) return;
  navigator.serviceWorker.addEventListener("controllerchange", () => window.location.reload(), { once: true });
  waiting.postMessage({ type: "SKIP_WAITING" });
}

export function useUpdateAvailable(): boolean {
  return useSyncExternalStore(
    (cb) => {
      updateListeners.add(cb);
      return () => updateListeners.delete(cb);
    },
    () => waiting !== null,
    () => false,
  );
}

// ---- online / offline ------------------------------------------------------------------------

function subscribeOnline(cb: () => void) {
  window.addEventListener("online", cb);
  window.addEventListener("offline", cb);
  return () => {
    window.removeEventListener("online", cb);
    window.removeEventListener("offline", cb);
  };
}

/** What the browser reports. It can say "online" on a dead network, never "offline" on a live one. */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribeOnline, () => navigator.onLine, () => true);
}
