import { useEffect, useState } from "react";
import { CheckCircle2, WifiOff } from "lucide-react";
import { useOnline } from "./pwa";

/**
 * The small online/offline indicator. Offline it stays until the connection is back and says
 * what that means: nothing is invented, and changes cannot be saved. When the connection
 * returns it says so for a few seconds and goes away. Online, it shows nothing at all.
 * `quiet`: the full offline page is on screen and already says it, so only the return is announced.
 * It enters with the shared `.enter` settle (motion.css: "soft, quick" from the Feel model),
 * which is switched off for reduced motion.
 */
export function OfflineBanner({ quiet = false }: { quiet?: boolean }) {
  const online = useOnline();
  const [wasOffline, setWasOffline] = useState(false);
  // Adjusted while rendering, as React advises for state that follows a changed value.
  if (!online && !wasOffline) setWasOffline(true);
  useEffect(() => {
    if (!online || !wasOffline) return;
    const gone = setTimeout(() => setWasOffline(false), 4000); // how long the message stays; not a motion
    return () => clearTimeout(gone);
  }, [online, wasOffline]);

  return (
    <div role="status" aria-live="polite" data-testid="connection-status">
      {!online && !quiet && (
        <div key="offline" className="enter pointer-events-auto flex items-start gap-3 rounded-md border border-line bg-surface p-3 shadow-pop">
          <WifiOff aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
          <div>
            <p className="t-body font-[560]">You are offline</p>
            <p className="t-small text-muted">Pages that need data can&apos;t load, and changes can&apos;t be saved until you reconnect.</p>
          </div>
        </div>
      )}
      {online && wasOffline && (
        <div key="online" className="enter pointer-events-auto inline-flex items-center gap-2 rounded-md border border-line bg-surface px-3 py-2 shadow-pop">
          <CheckCircle2 aria-hidden className="size-4 text-success" />
          <p className="t-small font-[560]">Back online</p>
        </div>
      )}
    </div>
  );
}
