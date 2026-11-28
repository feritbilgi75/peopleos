import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { day } from "@/features/people/format";

/** One label and value of a record, in a definition list. */
export function Field({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="grid grid-cols-[9rem_1fr] gap-3 py-2">
      <dt className="t-small text-muted">{label}</dt>
      <dd className="t-body">{value}</dd>
    </div>
  );
}

const money = (v: string | number, currency: string) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency, maximumFractionDigits: 0 }).format(Number(v));

/**
 * The pay record of one employee. The server decides who may read it (the person themselves
 * or `compensation:read:all`); callers show this only where that is likely, and a refusal
 * appears as the ordinary "your role doesn't include access" message.
 */
export function CompensationTab({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["compensation", id], queryFn: () => api.compensation(id), retry: false });
  if (q.isPending) return <Skeleton className="h-24 w-full" />;
  if (q.isError) return <ErrorState error={q.error} />;
  const c = q.data;
  return (
    <dl className="divide-y divide-line">
      <Field label="Annual base" value={<span className="tabular">{money(c.annual_base, c.currency)}</span>} />
      <Field label="Bonus target" value={<span className="tabular">{Number(c.bonus_target_pct)}%</span>} />
      <Field label="Pay grade" value={c.pay_grade} />
      <Field label="Effective from" value={day(c.effective_from)} />
    </dl>
  );
}
