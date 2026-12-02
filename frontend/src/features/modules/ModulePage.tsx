import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { useAuth } from "@/app/auth";
import { api, type HrmModule } from "@/services/api";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, scopeLabel, scopeTone } from "@/components/ui/StatusPill";
import { NotFoundPage } from "@/features/modules/StatusPages";
import { screensFor } from "./screens";

/** What the status means for the reader. The status itself always comes from the catalogue API. */
function explainer(m: HrmModule): string {
  if (m.status === "architecture_only") {
    return "This module is part of the PeopleOS architecture: its responsibilities, interfaces, events and data ownership are designed, but it is not built in this prototype. Nothing on this page is live functionality.";
  }
  const built = "This module is built in this prototype. Its screens, permissions and audit trail work end to end on fictional demo data; no page shows a real person's record.";
  const partial = m.features.some((f) => f.status === "partial") ? " Some features are built only in part; each one says what is missing." : "";
  return m.key === "experience"
    ? `${built}${partial} The first handout's "Marketing Automation Module" was read as this module (RC-001, 24 November 2026). The updated handout asks for the whole HRM, so this is one of four built modules. It reads employee and talent data from Modules 1 and 2 through defined interfaces.`
    : `${built}${partial}`;
}

export function ModulePage() {
  const { key } = useParams();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["modules"], queryFn: api.modules, staleTime: 5 * 60_000 });
  if (q.isPending) return <Skeleton className="h-64 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const m = q.data.modules.find((x) => x.key === key);
  if (!m) return <NotFoundPage />;
  return (
    <div className="flex flex-col gap-8">
      <PageHeader title={`${m.number}. ${m.name}`} description={m.purpose} actions={<StatusPill tone={scopeTone[m.status]}>{scopeLabel[m.status]}</StatusPill>} />
      <p className="enter t-body text-muted measure">{explainer(m)}</p>
      <Panel className="enter" title="Features" description="As defined in the assignment brief, with their status in this build.">
        <ul className="divide-y divide-line">
          {m.features.map((f) => {
            const screens = f.status === "architecture_only" ? [] : screensFor(f.key, can);
            return (
              <li key={f.key} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
                <div className="min-w-0">
                  <p className="t-body font-[580]">
                    {f.name} <span className="t-small font-normal text-subtle">{f.pdf_ref}</span>
                  </p>
                  <p className="t-small text-muted measure">{f.summary}</p>
                  {f.note && <p className="t-small text-muted measure">{f.note}</p>}
                  {screens.length > 0 && (
                    <ul aria-label={`Open ${f.name}`} className="flex flex-wrap gap-x-4 gap-y-1 pt-1.5">
                      {screens.map((s) => (
                        <li key={s.to}><Link to={s.to} className="inline-flex min-h-8 items-center t-small font-[550] text-accent hover:underline">{s.label}</Link></li>
                      ))}
                    </ul>
                  )}
                </div>
                <StatusPill tone={scopeTone[f.status]} className="self-start">{scopeLabel[f.status]}</StatusPill>
              </li>
            );
          })}
        </ul>
      </Panel>
      {m.features.some((f) => f.status === "synthetic_fixture") && (
        <p className="t-small text-muted measure">
          Features marked “Synthetic data” are not implemented as HR functionality. A read-only adapter supplies fictional records so other parts of PeopleOS have realistic data.
          {can("directory:read") && (
            <>
              {" "}You can browse them in the <Link to="/directory" className="text-accent hover:underline">people directory</Link>.
            </>
          )}
        </p>
      )}
    </div>
  );
}
