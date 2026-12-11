import { OfflineBanner } from "./OfflineBanner";
import { UpdateToast } from "./UpdateToast";

/** Where the connection indicator and the update notice sit: bottom left, above the page, away from the toasts on the right. */
export function PwaDock() {
  return (
    <div className="pointer-events-none fixed bottom-4 left-4 z-[55] flex w-[360px] max-w-[calc(100vw-2rem)] flex-col items-start gap-2">
      <UpdateToast />
      <OfflineBanner />
    </div>
  );
}
