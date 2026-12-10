import * as RD from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { Button } from "./Button";
import { cn } from "@/lib/cn";
import { useEscapeBelowToast } from "./escape";

const overlay =
  "fixed inset-0 z-40 bg-rail/40 data-[state=open]:animate-[fade-in_var(--dur-slow)_var(--ease-out)]";

export function Dialog({
  open, onOpenChange, title, description, children, footer, side = false,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
  /** Render as a right-hand sheet (record details) instead of a centred dialog. */
  side?: boolean;
}) {
  const content = useRef<HTMLDivElement>(null);
  // Most dialogs here open from state, not from a Radix trigger, and Radix only returns focus to a
  // trigger it knows. So remember what had focus when the dialog opened and give it back on close.
  const opener = useRef<HTMLElement | null>(null);
  useEscapeBelowToast(open, () => onOpenChange(false), content);
  return (
    <RD.Root open={open} onOpenChange={onOpenChange}>
      <RD.Portal>
        <RD.Overlay className={overlay} />
        <RD.Content
          ref={content}
          onOpenAutoFocus={() => {
            opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
          }}
          onCloseAutoFocus={(e) => {
            const back = opener.current;
            opener.current = null;
            if (back?.isConnected && back !== document.body) {
              e.preventDefault();
              back.focus();
            }
          }}
          className={cn(
            "fixed z-50 flex flex-col bg-surface shadow-pop focus:outline-none",
            side
              ? "inset-y-0 right-0 w-full max-w-[520px] data-[state=open]:animate-[sheet-in_var(--dur-slow)_var(--ease-out)]"
              : "left-1/2 top-[12vh] w-[min(92vw,480px)] -translate-x-1/2 rounded-lg data-[state=open]:animate-[pop-in_var(--dur-slow)_var(--ease-out)]",
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
            <div>
              <RD.Title className="t-heading">{title}</RD.Title>
              {description ? (
                <RD.Description className="t-small text-muted">{description}</RD.Description>
              ) : (
                <RD.Description className="sr-only">{title}</RD.Description>
              )}
            </div>
            <RD.Close asChild>
              <button aria-label="Close" className="grid size-8 place-items-center rounded-md text-muted hover:bg-sunken hover:text-ink">
                <X aria-hidden className="size-4" />
              </button>
            </RD.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">{children}</div>
          {footer && <div className="flex justify-end gap-2 border-t border-line px-6 py-3">{footer}</div>}
        </RD.Content>
      </RD.Portal>
    </RD.Root>
  );
}

export function ConfirmDialog({
  open, onOpenChange, title, body, confirmLabel, onConfirm, destructive, busy,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: string;
  body: ReactNode;
  confirmLabel: string;
  onConfirm: () => void;
  destructive?: boolean;
  busy?: boolean;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant={destructive ? "danger" : "primary"} loading={busy} onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="t-body text-muted">{body}</div>
    </Dialog>
  );
}
