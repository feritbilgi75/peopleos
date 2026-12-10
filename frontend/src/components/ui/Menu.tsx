import * as DM from "@radix-ui/react-dropdown-menu";
import * as TT from "@radix-ui/react-tooltip";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * Not modal: a modal Radix menu marks the whole page aria-hidden while the page behind it still has
 * focusable controls, which axe reports as aria-hidden-focus (serious). The menu still closes on
 * Escape or an outside press and keeps focus on its items while open.
 */
export function MenuRoot(props: DM.DropdownMenuProps) {
  return <DM.Root modal={false} {...props} />;
}
export const MenuTrigger = DM.Trigger;

export function MenuContent({ children, align = "end" }: { children: ReactNode; align?: "start" | "end" }) {
  return (
    <DM.Portal>
      <DM.Content
        align={align}
        sideOffset={6}
        className="z-50 min-w-[220px] rounded-md border border-line bg-surface p-1 shadow-pop data-[state=open]:animate-[pop-in_var(--dur-med)_var(--ease-out)]"
      >
        {children}
      </DM.Content>
    </DM.Portal>
  );
}

export function MenuItem({ children, onSelect, danger, className }: { children: ReactNode; onSelect?: () => void; danger?: boolean; className?: string }) {
  return (
    <DM.Item
      onSelect={onSelect}
      className={cn(
        "flex h-9 cursor-default items-center gap-2 rounded-sm px-2.5 t-body outline-none",
        "data-[highlighted]:bg-sunken",
        danger ? "text-danger" : "text-ink",
        className,
      )}
    >
      {children}
    </DM.Item>
  );
}

export const MenuSeparator = () => <DM.Separator className="my-1 h-px bg-line" />;
export const MenuLabel = ({ children }: { children: ReactNode }) => (
  <DM.Label className="px-2.5 py-2">{children}</DM.Label>
);

export function Tooltip({ content, children, side = "right" }: { content: string; children: ReactNode; side?: "right" | "bottom" | "top" }) {
  return (
    <TT.Root delayDuration={300}>
      <TT.Trigger asChild>{children}</TT.Trigger>
      <TT.Portal>
        <TT.Content side={side} sideOffset={8} className="z-50 rounded-sm bg-rail px-2 py-1 t-micro text-rail-strong shadow-pop">
          {content}
        </TT.Content>
      </TT.Portal>
    </TT.Root>
  );
}
