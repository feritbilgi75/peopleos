import * as RT from "@radix-ui/react-toast";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { CheckCircle2, AlertTriangle, X } from "lucide-react";
import { holdToastForDialog } from "./escape";

interface ToastItem { id: number; title: string; body?: string; tone: "success" | "error" }
const Ctx = createContext<(t: Omit<ToastItem, "id">) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((t: Omit<ToastItem, "id">) => setItems((xs) => [...xs, { ...t, id: Date.now() + Math.random() }]), []);
  return (
    <Ctx.Provider value={push}>
      <RT.Provider swipeDirection="right" duration={5000}>
        {children}
        {items.map((t) => (
          <RT.Root
            key={t.id}
            onEscapeKeyDown={holdToastForDialog}
            onOpenChange={(open) => !open && setItems((xs) => xs.filter((x) => x.id !== t.id))}
            className="flex items-start gap-3 rounded-md border border-line bg-surface p-3 pr-2 shadow-pop data-[state=open]:animate-[sheet-in_var(--dur-med)_var(--ease-out)]"
          >
            {t.tone === "success" ? (
              <CheckCircle2 aria-hidden className="mt-0.5 size-4 text-success" />
            ) : (
              <AlertTriangle aria-hidden className="mt-0.5 size-4 text-danger" />
            )}
            <div className="flex-1">
              <RT.Title className="t-body font-[560]">{t.title}</RT.Title>
              {t.body && <RT.Description className="t-small text-muted">{t.body}</RT.Description>}
            </div>
            <RT.Close aria-label="Dismiss" className="grid size-7 place-items-center rounded-sm text-muted hover:bg-sunken">
              <X aria-hidden className="size-3.5" />
            </RT.Close>
          </RT.Root>
        ))}
        <RT.Viewport className="fixed bottom-4 right-4 z-[60] flex w-[360px] max-w-[calc(100vw-2rem)] flex-col gap-2 outline-none" />
      </RT.Provider>
    </Ctx.Provider>
  );
}

export const useToast = () => useContext(Ctx);
