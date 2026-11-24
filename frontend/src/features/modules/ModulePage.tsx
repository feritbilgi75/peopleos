import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { api } from "@/services/api";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, scopeLabel, scopeTone } from "@/components/ui/StatusPill";
import { NotFoundPage } from "@/features/modules/StatusPages";

const EXPLAINER: Record<string, string> = {
  architecture_only:
    "This module is part of the PeopleOS architecture: its responsibilities, interfaces, events and data ownership are designed, but it is not built in this prototype. Nothing on this page is live functionality.",
  awaiting_scope_confirmation:
    "This is the proposed implementation scope and is not built yet.",
  implemented:
    "This is the module built in this prototype. The assignment's \"Marketing Automation Module\" was clarified to mean this module (RC-001, confirmed 24 November 2026). It uses read-only fictional data from Modules 1 and 2, which are not built.",
};

export function ModulePage() {
  const { key } = useParams();
  const q = useQuery({ queryKey: ["modules"], queryFn: api.modules, staleTime: 5 * 60_000 });
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const m = q.data.modules.find((x) => x.key === key);
  if (!m) return <NotFoundPage />;
  return (
    <div className="flex flex-col gap-8">
      <PageHeader title={`${m.number}. ${m.name}`} description={m.purpose} actions={<StatusPill tone={scopeTone[m.status]}>{scopeLabel[m.status]}</StatusPill>} />
      <p className="t-body text-muted measure">{EXPLAINER[m.status]}</p>
      {m.status === "implemented" && (
        <ul className="flex flex-wrap gap-2">
          {([["/copilot", "Ask HR"], ["/requests", "Requests"], ["/surveys", "Surveys"], ["/growth", "My skills"]] as const).map(([to, label]) => (
            <li key={to}><Link to={to} className="inline-flex h-8 items-center rounded-md border border-line-strong bg-surface px-3 t-small font-[550] hover:border-accent hover:text-accent">{label}</Link></li>
          ))}
        </ul>
      )}
      <Panel title="Features" description="As defined in the assignment brief.">
        <ul className="divide-y divide-line">
          {m.features.map((f) => (
            <li key={f.key} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
              <div className="min-w-0">
                <p className="t-body font-[580]">
                  {f.name} <span className="t-small font-normal text-subtle">{f.pdf_ref}</span>
                </p>
                <p className="t-small text-muted measure">{f.summary}</p>
              </div>
              <StatusPill tone={scopeTone[f.status]} className="self-start">{scopeLabel[f.status]}</StatusPill>
            </li>
          ))}
        </ul>
      </Panel>
      {m.features.some((f) => f.status === "synthetic_fixture") && (
        <p className="t-small text-muted measure">
          Features marked “Synthetic data” are not implemented as HR functionality. A read-only adapter supplies fictional records so other parts of PeopleOS have realistic data; you can browse them in the{" "}
          <Link to="/directory" className="text-accent hover:underline">people directory</Link>.
        </p>
      )}
    </div>
  );
}
