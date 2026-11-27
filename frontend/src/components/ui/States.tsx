import type { ReactNode } from "react";
import { AlertTriangle, Inbox, ShieldX } from "lucide-react";
import { ApiError } from "@/services/api";
import { Button } from "./Button";
import { cn } from "@/lib/cn";

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-sm bg-sunken", className)} />;
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="enter flex flex-col items-start gap-2 rounded-md border border-dashed border-line-strong bg-surface p-8">
      <Inbox aria-hidden className="size-5 text-subtle" />
      <p className="t-heading">{title}</p>
      {children && <div className="t-body text-muted measure">{children}</div>}
      {action}
    </div>
  );
}

/** Explains what went wrong and what to do next; shows the request id for support. */
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const e = error instanceof ApiError ? error : null;
  const forbidden = e?.status === 403;
  const Icon = forbidden ? ShieldX : AlertTriangle;
  const title = forbidden
    ? "Your role doesn't include access to this"
    : e?.status === 0
      ? "Can't reach PeopleOS"
      : "This didn't load";
  return (
    <div role="alert" className="enter flex flex-col items-start gap-2 rounded-md border border-line bg-surface p-6">
      <Icon aria-hidden className={cn("size-5", forbidden ? "text-neutral" : "text-danger")} />
      <p className="t-heading">{title}</p>
      <p className="t-body text-muted measure">
        {forbidden
          ? "Access is decided by your role and your relationship to the record. Ask an HR administrator if you need it."
          : (e?.message ?? "An unexpected error occurred.")}
      </p>
      {e?.requestId && (
        <p className="t-small text-subtle">
          Reference for support: <code className="tabular">{e.requestId}</code>
        </p>
      )}
      {onRetry && !forbidden && (
        <Button variant="secondary" size="sm" onClick={onRetry}>Try again</Button>
      )}
    </div>
  );
}
