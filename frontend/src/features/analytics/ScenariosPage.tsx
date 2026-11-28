import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { analyticsApi, type ScenarioListItem } from "@/services/analytics/analytics";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { fmtInt, fmtMoney, signed } from "./format";
import { Guard, stagger } from "./shared";

export const MIN_COMPARE = 2;
export const MAX_COMPARE = 4;
const KIND: Record<string, string> = { hiring: "Hiring", restructuring: "Restructuring", compensation: "Pay raise" };

function Row({ s, index, picked, locked, onToggle }: { s: ScenarioListItem; index: number; picked: boolean; locked: boolean; onToggle: () => void }) {
  return (
    <tr className="enter enter-stagger border-b border-line last:border-0" style={stagger(index)}>
      <td className="h-12 w-12 px-4">
        <input type="checkbox" className="size-4 accent-[var(--color-ink)]" checked={picked} disabled={locked && !picked} onChange={onToggle} aria-label={`Compare ${s.name}`} />
      </td>
      <th scope="row" className="px-4 text-left font-normal">
        <Link to={`/analytics/scenarios/${s.id}`} className="t-body font-[560] text-accent hover:underline">{s.name}</Link>
        <p className="t-small text-muted">{s.lever_kinds.length === 0 ? "No levers" : s.lever_kinds.map((k) => KIND[k] ?? k).join(", ")}</p>
      </th>
      <td className="hidden px-4 t-body md:table-cell">{s.owner_name ?? "Former user"}</td>
      <td className="hidden px-4 t-body tabular md:table-cell">{s.as_of}</td>
      <td className="px-4 text-right t-body tabular">{signed(s.headcount_delta, fmtInt(Math.abs(s.headcount_delta)))}</td>
      <td className="px-4 text-right t-body tabular">{signed(s.cost_delta, fmtMoney(Math.abs(s.cost_delta)))}</td>
    </tr>
  );
}

function Scenarios() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [picked, setPicked] = useState<number[]>([]);
  const q = useQuery({ queryKey: ["analytics", "scenarios"], queryFn: analyticsApi.scenarios });
  const toggle = (id: number) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length < MAX_COMPARE ? [...p, id] : p));
  const ready = picked.length >= MIN_COMPARE && picked.length <= MAX_COMPARE;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Scenarios"
        description="Save what-ifs about hiring, restructuring and pay, and compare two to four of them side by side."
        actions={can("analytics:plan") && (
          <Link to="/analytics/scenarios/new" className="inline-flex h-9 items-center gap-2 rounded-md bg-accent px-4 t-body font-[550] text-white hover:bg-accent-hover">
            <Plus aria-hidden className="size-4" /> New scenario
          </Link>
        )} />
      {q.isPending && <div role="status"><span className="sr-only">Loading scenarios</span><Skeleton className="h-48 w-full" /></div>}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data?.length === 0 && (
        <EmptyState title="No saved scenarios yet">
          A scenario starts from today's headcount and cost and shows twelve months ahead.{can("analytics:plan") ? " Build the first one with New scenario." : ""}
        </EmptyState>
      )}
      {q.data && q.data.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <Button disabled={!ready} onClick={() => navigate(`/analytics/scenarios/compare?ids=${picked.join(",")}`)}>Compare selected</Button>
            <p className="t-small text-muted" aria-live="polite">
              {picked.length === 0 ? "Tick two to four scenarios to compare them."
                : picked.length < MIN_COMPARE ? `${picked.length} selected. Tick at least one more.`
                  : picked.length === MAX_COMPARE ? `${picked.length} selected, the most you can compare.`
                    : `${picked.length} selected.`}
            </p>
          </div>
          <div className="overflow-x-auto rounded-md border border-line bg-surface">
            <table className="w-full border-collapse text-left">
              <caption className="sr-only">Saved scenarios with year-end headcount change and 12-month cost change</caption>
              <thead>
                <tr className="border-b border-line bg-sunken/60">
                  <th scope="col" className="h-10 px-4 t-small font-[560] text-muted"><span className="sr-only">Compare</span></th>
                  <th scope="col" className="px-4 t-small font-[560] text-muted">Scenario</th>
                  <th scope="col" className="hidden px-4 t-small font-[560] text-muted md:table-cell">Owner</th>
                  <th scope="col" className="hidden px-4 t-small font-[560] text-muted md:table-cell">As of</th>
                  <th scope="col" className="px-4 text-right t-small font-[560] text-muted">Year-end headcount</th>
                  <th scope="col" className="px-4 text-right t-small font-[560] text-muted">Cost over 12 months</th>
                </tr>
              </thead>
              <tbody>
                {q.data.map((s, i) => (
                  <Row key={s.id} s={s} index={i} picked={picked.includes(s.id)} locked={picked.length >= MAX_COMPARE} onToggle={() => toggle(s.id)} />
                ))}
              </tbody>
            </table>
          </div>
          <p className="t-small text-muted measure">Changes are against a baseline where nobody is replaced after leaving. Money is in TRY.</p>
        </>
      )}
    </div>
  );
}

/** /analytics/scenarios (MODULE3_PLAN.md 3.5). */
export function ScenariosPage() {
  return (
    <Guard all={["analytics:read:all", "analytics:cost:read"]}>
      <Scenarios />
    </Guard>
  );
}
