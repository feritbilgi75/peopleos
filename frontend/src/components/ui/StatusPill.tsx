import { cn } from "@/lib/cn";

export type Tone = "success" | "warning" | "danger" | "neutral" | "info";

const tones: Record<Tone, string> = {
  success: "bg-success-soft text-success",
  warning: "bg-warning-soft text-warning",
  danger: "bg-danger-soft text-danger",
  neutral: "bg-neutral-soft text-neutral",
  info: "bg-accent-soft text-accent-hover",
};

/** Status is always text + colour, never colour alone (DESIGN_SYSTEM §9). */
export function StatusPill({ tone, children, className }: { tone: Tone; children: React.ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-sm px-2 py-0.5 t-micro whitespace-nowrap", tones[tone], className)}>
      <span aria-hidden className="size-1.5 rounded-full bg-current" />
      {children}
    </span>
  );
}

export const scopeTone = {
  implemented: "success",
  awaiting_scope_confirmation: "warning",
  architecture_only: "neutral",
  synthetic_fixture: "info",
} as const satisfies Record<string, Tone>;

export const scopeLabel = {
  implemented: "Implemented",
  awaiting_scope_confirmation: "Awaiting scope confirmation",
  architecture_only: "Architecture only",
  synthetic_fixture: "Synthetic data",
} as const;
