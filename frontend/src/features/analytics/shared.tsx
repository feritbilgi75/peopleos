import type { CSSProperties, ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth, type Permission } from "@/app/auth";
import { api, ApiError } from "@/services/api";
import { SelectField } from "@/components/ui/Fields";
import { Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { ForbiddenPage } from "@/features/modules/StatusPages";
import { BAND_LABEL } from "./format";
import "./analytics.css";

/**
 * The page's own permission check. The router guard and the menu already hide what a role may not
 * open, but a page must not rely on that: with no permission it renders the 403 page and never
 * mounts its children, so no request for the protected data is made.
 * `any`: at least one of these. `all`: every one of these.
 */
export function Guard({ any, all, children }: { any?: Permission[]; all?: Permission[]; children: ReactNode }) {
  const { can, loading } = useAuth();
  if (loading) return <Skeleton className="h-64 w-full" />;
  const allowed = (!any || any.some(can)) && (!all || all.every(can));
  return allowed ? <>{children}</> : <ForbiddenPage />;
}

/** Index for the quiet stagger in analytics.css. Capped so a long list never makes the last row wait. */
export const stagger = (i: number): CSSProperties => ({ "--i": Math.min(i, 8) }) as CSSProperties;

export const message = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

export function useDepartments() {
  return useQuery({ queryKey: ["departments"], queryFn: api.departments, staleTime: 5 * 60_000 });
}

/** Department filter. An empty value means the whole company. */
export function DepartmentSelect({ value, onChange, label = "Department", allLabel = "Whole company", className }: {
  value: string;
  onChange: (v: string) => void;
  label?: string;
  allLabel?: string;
  className?: string;
}) {
  const q = useDepartments();
  return (
    <SelectField label={label} value={value} onChange={(e) => onChange(e.target.value)} placeholder={allLabel} className={className}
      options={(q.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))} />
  );
}

const BAND_TONE = { low: "neutral", medium: "warning", high: "danger" } as const;

/** A risk band as text plus colour, never colour alone. */
export function BandPill({ band }: { band: string }) {
  return <StatusPill tone={BAND_TONE[band as keyof typeof BAND_TONE] ?? "neutral"}>{BAND_LABEL[band] ?? band} risk</StatusPill>;
}

export const SYNTHETIC_NOTICE = "Trained on synthetic demo data. These numbers say nothing about real people.";

/** Shown on every attrition screen, with or without a model: the data behind it is made up. */
export function SyntheticNotice({ text }: { text?: string }) {
  return (
    <div role="note" className="enter flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md bg-warning-soft px-4 py-3 t-small text-ink">
      <StatusPill tone="warning">Synthetic data</StatusPill>
      <span className="measure">{text ?? SYNTHETIC_NOTICE}</span>
    </div>
  );
}

/** A short notice that says what a number is or is not. It uses the entrance motion of every other new thing. */
export function Notice({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <div role="note" className="enter rounded-md bg-sunken px-4 py-3 t-small text-ink measure">
      {title && <p className="font-[600]">{title}</p>}
      <div className={title ? "text-muted" : undefined}>{children}</div>
    </div>
  );
}
