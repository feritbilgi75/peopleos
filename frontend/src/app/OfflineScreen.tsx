import type { ReactNode } from "react";
import { WifiOff } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { useAuth } from "./auth";
import { useOnline } from "./pwa";

/**
 * The page a person sees when the app opens without a connection and the API cannot say who
 * they are. The app shell is open (it comes from the service worker); the data is not, because
 * no API answer is ever stored on the device. No figure or name is shown here.
 */
export function OfflineScreen() {
  return (
    <main className="grid min-h-dvh place-items-center bg-paper p-4">
      <div className="enter flex w-full max-w-[460px] flex-col items-start gap-3 rounded-lg border border-line bg-surface p-6 shadow-pop">
        <WifiOff aria-hidden className="size-5 text-warning" />
        <h1 className="t-title">You are offline</h1>
        <p className="t-body text-muted">
          PeopleOS shows HR data only while it is connected. The app is open, but nothing from your last visit is kept on this
          device, and changes can&apos;t be saved until you reconnect.
        </p>
        <p className="t-small text-subtle">This page opens again by itself when your connection is back.</p>
        <Button variant="secondary" className="pointer-coarse:h-11" onClick={() => window.location.reload()}>Try again</Button>
      </div>
    </main>
  );
}

/** Offline and not signed in (so no session to keep on screen): the offline page replaces the app. */
export function OfflineGate({ children }: { children: ReactNode }) {
  const online = useOnline();
  const { user } = useAuth();
  if (!online && !user) return <OfflineScreen />;
  return <>{children}</>;
}
