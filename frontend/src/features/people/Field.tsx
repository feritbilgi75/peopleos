import type { ReactNode } from "react";

/** One row of a definition list: a quiet label and its value. */
export function Field({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="grid gap-x-3 gap-y-0.5 py-2.5 sm:grid-cols-[11rem_1fr] sm:items-baseline">
      <dt className="t-small text-muted">{label}</dt>
      <dd className="t-body min-w-0 break-words">{value}</dd>
    </div>
  );
}
