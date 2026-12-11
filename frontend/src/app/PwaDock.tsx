import { useAuth } from "./auth";
import { OfflineBanner } from "./OfflineBanner";
import { useOnline } from "./pwa";
import { UpdateToast } from "./UpdateToast";

/** Where the connection indicator and the update notice sit: bottom left (beside the side menu on a wide screen), away from the toasts on the right. */
export function PwaDock() {
  const online = useOnline();
  const { user } = useAuth();
  return (
    <div className="pointer-events-none fixed bottom-4 left-4 z-[55] md:left-[calc(var(--rail-width)+1rem)] flex w-[360px] max-w-[calc(100vw-2rem)] flex-col items-start gap-2">
      <UpdateToast />
      {/* With no signed-in person the offline page replaces the app and says the same thing: no second notice. */}
      <OfflineBanner quiet={!online && !user} />
    </div>
  );
}
