import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { ArrowUpRight, Info } from "lucide-react";
import { roleLabel, useAuth } from "@/app/auth";
import { api } from "@/services/api";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, scopeLabel, scopeTone } from "@/components/ui/StatusPill";
import { PageHeader, Panel } from "@/components/ui/Page";
import { stagger } from "@/features/me/shared";
import { accessFor } from "./access";

function WaitingForYou() {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["summary"], queryFn: api.summary, refetchInterval: 60_000 });
  if (q.isPending) return <Skeleton className="h-20 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const rows = [
    can("workflow:approve") && { to: "/approvals", n: q.data.awaiting_my_decision, one: "request needs your decision", many: "requests need your decision" },
    { to: "/requests", n: q.data.open_requests, one: "of your requests is still open", many: "of your requests are still open" },
    { to: "/surveys", n: q.data.surveys_to_answer, one: "survey is waiting for your answers", many: "surveys are waiting for your answers" },
  ].filter(Boolean) as { to: string; n: number; one: string; many: string }[];
  const active = rows.filter((r) => r.n > 0);
  if (active.length === 0) return <p className="t-small text-muted">Nothing is waiting for you. <Link to="/copilot" className="text-accent hover:underline">Ask HR</Link> if you have a question.</p>;
  return (
    <ul className="flex flex-col gap-2">
      {active.map((r) => (
        <li key={r.to}>
          <Link to={r.to} className="group flex items-baseline gap-2 t-body hover:text-accent">
            <span className="t-heading tabular">{r.n}</span>
            <span>{r.n === 1 ? r.one : r.many}</span>
            <ArrowUpRight aria-hidden className="size-3.5 self-center text-subtle group-hover:text-accent" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

function greeting(d = new Date()) {
  const h = d.getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function LeaveSummary({ employeeId }: { employeeId: number }) {
  const q = useQuery({ queryKey: ["leave", employeeId], queryFn: () => api.leave(employeeId) });
  if (q.isPending) return <Skeleton className="h-16 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  return (
    <dl className="divide-y divide-line">
      {q.data.map((b) => (
        <div key={b.leave_type} className="flex items-baseline justify-between gap-3 py-2 first:pt-0 last:pb-0">
          <dt className="t-body capitalize">{b.leave_type}</dt>
          <dd className="t-body tabular">
            <span className="font-[600]">{Number(b.remaining_days)}</span>
            <span className="text-muted"> of {Number(b.entitled_days)} days left</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function OverviewPage() {
  const { user, can } = useAuth();
  const modules = useQuery({ queryKey: ["modules"], queryFn: api.modules, staleTime: 5 * 60_000 });
  if (!user) return null;
  const first = user.display_name.split(" ")[0];
  const areas = accessFor(user.permissions);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title={`${greeting()}, ${first}`}
        description={`Signed in as ${roleLabel[user.role] ?? user.role}. Each module below shows what is built and what your role can open.`}
      />

      {modules.data && (
        <div role="note" className="enter flex gap-3 rounded-md border border-line bg-surface px-4 py-3">
          <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-muted" />
          <p className="t-small text-ink measure">{modules.data.scope_notice}</p>
        </div>
      )}

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Panel className="enter" title="Product scope" description="The four modules defined by the assignment, and where each stands in this build.">
          {modules.isPending && <Skeleton className="h-64 w-full" />}
          {modules.isError && <ErrorState error={modules.error} onRetry={() => modules.refetch()} />}
          {modules.data && (
            <ol className="divide-y divide-line">
              {modules.data.modules.map((m) => (
                <li key={m.key} className="grid grid-cols-[2rem_1fr] gap-x-3 py-4 first:pt-0 last:pb-0">
                  <span className="t-heading tabular text-subtle" aria-hidden>{m.number}</span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <Link to={`/modules/${m.key}`} className="group inline-flex items-center gap-1 t-body font-[600] text-ink hover:text-accent">
                        {m.name}
                        <ArrowUpRight aria-hidden className="size-3.5 opacity-0 transition-opacity group-hover:opacity-100" />
                      </Link>
                      <StatusPill tone={scopeTone[m.status]}>{scopeLabel[m.status]}</StatusPill>
                    </div>
                    <p className="pt-1 t-small text-muted measure">{m.purpose}</p>
                    <p className="pt-1.5 t-small text-subtle">
                      {m.features.map((f) => f.name).join(", ")}
                    </p>
                  </div>
                </li>
              ))}
              <li className="grid grid-cols-[2rem_1fr] gap-x-3 pt-4">
                <span aria-hidden />
                <div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="t-body font-[600]">Shared platform</span>
                    <StatusPill tone="success">Implemented</StatusPill>
                  </div>
                  <ul className="pt-1 t-small text-muted">
                    {modules.data.platform.map((f) => (
                      <li key={f.key}>
                        <span className="text-ink">{f.name}.</span> {f.summary}
                      </li>
                    ))}
                  </ul>
                </div>
              </li>
            </ol>
          )}
        </Panel>

        <div className="flex flex-col gap-8">
          {can("experience:use") && (
            <Panel className="enter" title="Waiting for you" >
              <WaitingForYou />
            </Panel>
          )}
          <Panel className="enter" title="What you can do">
            <div className="flex flex-col gap-4">
              {areas.map((a, i) => (
                <section key={a.label} aria-label={a.label} className="enter" style={stagger(i)}>
                  <h3 className="pb-1.5 t-small font-[600]">{a.label}</h3>
                  <ul className="flex flex-col gap-1.5 t-small">
                    {a.items.map((item) => (
                      <li key={item.permission} className="flex gap-2">
                        <span aria-hidden className="mt-[7px] size-1.5 shrink-0 rounded-full bg-success" />
                        {item.to ? <Link to={item.to} className="hover:text-accent hover:underline">{item.text}</Link> : item.text}
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
              {areas.length === 0 && <p className="t-small text-muted">Your role has no data permissions.</p>}
            </div>
            <p className="mt-4 t-small text-muted">Permissions come from your role and are checked by the server on every request.</p>
          </Panel>

          {user.employee_id && can("directory:read") && (
            <Panel
              className="enter"
              title="Your leave this year"
              description="Demo data, not real people."
              actions={<Link to="/leave" className="t-small font-[550] text-accent hover:underline">Open leave</Link>}
            >
              <LeaveSummary employeeId={user.employee_id} />
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
