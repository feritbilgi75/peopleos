import { useEffect, type RefObject } from "react";

/**
 * Escape closes the top-most dialog or sheet, even with a notification on screen.
 *
 * Radix lets only the newest layer answer Escape, and a toast is a layer. A toast raised after a
 * dialog opened therefore swallowed the key: the first Escape closed the toast and the dialog
 * stayed. Two small pieces fix it:
 *  - `holdToastForDialog` (the toast's onEscapeKeyDown) keeps the toast open while a dialog is
 *    open and focus is not inside the toast, and marks the key as "held".
 *  - `useEscapeBelowToast` (each dialog) closes the top-most open dialog on a held key.
 * Radix's own handling is untouched in every other case, so nothing runs twice.
 */
const held = new WeakSet<Event>();

const OPEN_TOAST = "[data-swipe-direction][data-state='open']";
const OPEN_DIALOG = "[role='dialog'][data-state='open']";

/** Toast side: let the dialog under the toast take this Escape, and keep the toast. */
export function holdToastForDialog(e: KeyboardEvent) {
  const inToast = Array.from(document.querySelectorAll(OPEN_TOAST)).some((t) => t.contains(e.target as Node));
  if (inToast || document.querySelector(OPEN_DIALOG) === null) return;
  held.add(e);
  e.preventDefault(); // Radix then skips closing the toast
}

/** Dialog side: close this dialog when Escape was held by a toast and this is the top-most dialog. */
export function useEscapeBelowToast(open: boolean, onClose: () => void, contentRef: RefObject<HTMLElement | null>) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !held.has(e)) return;
      const dialogs = document.querySelectorAll(OPEN_DIALOG);
      if (dialogs[dialogs.length - 1] === contentRef.current) onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose, contentRef]);
}
