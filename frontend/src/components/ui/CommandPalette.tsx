import { Command } from "cmdk";
import * as RD from "@radix-ui/react-dialog";
import { Search } from "lucide-react";
import { useRef } from "react";
import { useNavigate } from "react-router";
import type { NavGroup } from "@/app/navigation";
import { useEscapeBelowToast } from "./escape";

/** ⌘K / Ctrl+K jump-to: lists only destinations the user's role can open. */
export function CommandPalette({ open, onOpenChange, groups }: { open: boolean; onOpenChange: (o: boolean) => void; groups: NavGroup[] }) {
  const navigate = useNavigate();
  const content = useRef<HTMLDivElement>(null);
  useEscapeBelowToast(open, () => onOpenChange(false), content);
  return (
    <RD.Root open={open} onOpenChange={onOpenChange}>
      <RD.Portal>
        <RD.Overlay className="fixed inset-0 z-40 bg-rail/30" />
        <RD.Content ref={content} className="fixed left-1/2 top-[14vh] z-50 w-[min(92vw,560px)] -translate-x-1/2 overflow-hidden rounded-lg border border-line bg-surface shadow-pop">
          <RD.Title className="sr-only">Go to</RD.Title>
          <RD.Description className="sr-only">Search pages you have access to</RD.Description>
          <Command label="Go to" loop>
            <div className="flex items-center gap-2 border-b border-line px-4">
              <Search aria-hidden className="size-4 text-subtle" />
              <Command.Input autoFocus placeholder="Go to a page…" className="h-12 flex-1 bg-transparent t-body outline-none placeholder:text-subtle" />
            </div>
            <Command.List className="max-h-[50vh] overflow-y-auto p-1.5">
              <Command.Empty className="px-3 py-6 t-body text-muted">No page matches that.</Command.Empty>
              {groups.map((g) => (
                <Command.Group key={g.label} heading={g.label} className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:t-small [&_[cmdk-group-heading]]:text-subtle">
                  {g.items.map((i) => (
                    <Command.Item
                      key={i.to}
                      value={`${i.label} ${i.keywords ?? ""}`}
                      onSelect={() => {
                        onOpenChange(false);
                        navigate(i.to);
                      }}
                      className="flex h-10 cursor-default items-center gap-3 rounded-md px-2.5 t-body data-[selected=true]:bg-accent-soft data-[selected=true]:text-accent-hover"
                    >
                      <i.icon aria-hidden className="size-4" />
                      {i.label}
                    </Command.Item>
                  ))}
                </Command.Group>
              ))}
            </Command.List>
          </Command>
        </RD.Content>
      </RD.Portal>
    </RD.Root>
  );
}
