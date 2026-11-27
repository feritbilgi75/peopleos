import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { ArrowUpRight, Info } from "lucide-react";
import { roleLabel, useAuth, type Permission } from "@/app/auth";
import { api } from "@/services/api";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, scopeLabel, scopeTone } from "@/components/ui/StatusPill";
import { PageHeader, Panel } from "@/components/ui/Page";

const ACCESS_TEXT: Partial<Record<Permission, string>> = {
  "directory:read": "Look up colleagues in the people directory",
  "employee:read:team": "See full profiles and leave of the people who report to you",
  "employee:read:all": "See full employee profiles across the company",
  "compensation:read:all": "View compensation records (each view is audited)",
  "audit:read": "Read and verify the security audit log",
  "system:metrics:read": "Monitor system health and request metrics",
  "experience:use": "Ask HR questions, send requests, answer surveys and recognise colleagues",
  "workflow:approve": "Decide requests assigned to you or your team",
  "workflow:read:all": "See every request in the company",
  "workflow:admin": "Design request types and their approval routes",
  "policy:manage": "Publish new versions of policies",
  "talent:recommend": "Use skill matching and review recommendations",
  "talent:configure": "Maintain role profiles used for skill matching",
  "engagement:report": "See survey results above the anonymity threshold",
  "engagement:manage": "Create surveys and read the anonymous feedback inbox",
};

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
    <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-md border border-line bg-line">
      {q.data.map((b) => (
        <div key={b.leave_type} className="bg-surface px-3 py-3">
          <dt className="t-small capitalize text-muted">{b.leave_type}</dt>
          <dd className="pt-0.5">
            <span className="block t-heading tabular">{Number(b.remaining_days)}</span>
            <span className="block t-small text-muted tabular">of {Number(b.entitled_days)} days</span>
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
  // Module 1–3 permissions get their line when their screens ship (see ACCESS_TEXT).
  const perms = (user.permissions as Permission[]).filter((p) => ACCESS_TEXT[p]);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title={`${greeting()}, ${first}`}
        description={`Signed in as ${roleLabel[user.role] ?? user.role}. Module 4, HR experience and automation, is built; the other modules show their designed scope.`}
      />

      {modules.data && (
        <div role="note" className="flex gap-3 rounded-md border border-line bg-surface px-4 py-3">
          <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-muted" />
          <p className="t-small text-ink measure">{modules.data.scope_notice}</p>
        </div>
      )}

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Panel title="Product scope" description="The four modules defined by the assignment, and where each stands in this build.">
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
            <Panel title="Waiting for you">
              <WaitingForYou />
            </Panel>
          )}
          <Panel title="What you can do">
            <ul className="flex flex-col gap-2 t-small">
              {perms.map((p) => (
                <li key={p} className="flex gap-2">
                  <span aria-hidden className="mt-[7px] size-1.5 shrink-0 rounded-full bg-success" />
                  {ACCESS_TEXT[p] ?? p}
                </li>
              ))}
              {perms.length === 0 && <li className="text-muted">Your role has no data permissions.</li>}
            </ul>
            <p className="mt-4 t-small text-muted">Permissions come from your role and are checked by the server on every request.</p>
          </Panel>

          {user.employee_id && can("directory:read") && (
            <Panel title="Your leave this year" description="From the Core HR fixture adapter (fictional data).">
              <LeaveSummary employeeId={user.employee_id} />
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
