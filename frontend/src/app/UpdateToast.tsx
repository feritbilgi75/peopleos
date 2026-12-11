import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { applyUpdate, useUpdateAvailable } from "./pwa";

/**
 * A calm notice that a newer version of the app is ready. It never reloads by itself: the
 * person finishes what they are doing, then taps Reload. "Later" hides it until the next visit.
 * Enters with the shared `.enter` settle (motion.css), off for reduced motion.
 */
export function UpdateToast() {
  const available = useUpdateAvailable();
  const [later, setLater] = useState(false);
  if (!available || later) return null;
  return (
    <div role="status" className="enter pointer-events-auto flex items-start gap-3 rounded-md border border-line bg-surface p-3 shadow-pop">
      <RefreshCw aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />
      <div className="min-w-0 flex-1">
        <p className="t-body font-[560]">Update available</p>
        <p className="t-small text-muted">A new version of PeopleOS is ready. Reload when you are done with what you are doing.</p>
        <div className="mt-2 flex gap-2">
          <Button size="sm" className="pointer-coarse:h-11" onClick={applyUpdate}>Reload</Button>
          <Button size="sm" variant="ghost" className="pointer-coarse:h-11" onClick={() => setLater(true)}>Later</Button>
        </div>
      </div>
    </div>
  );
}
