import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { ArrowRight } from "lucide-react";
import { api } from "@/services/api";
import { essApi } from "@/services/hr/ess";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { PendingDecisions, TeamCalendar, TeamList } from "./TeamParts";
import { Section, TOUCH, weekRange } from "./shared";

/** Module 4 holds leave and HR request approvals. This page counts them and links to the inbox. */
function ApprovalsLink() {
  const inbox = useQuery({ queryKey: ["requests", "inbox"], queryFn: api.inbox });
  const waiting = (inbox.data ?? []).length;
  if (inbox.isPending || inbox.isError) return null;
  return (
    <Link to="/approvals" className="inline-flex min-h-[44px] w-fit items-center gap-1.5 t-body font-[550] text-accent hover:underline sm:min-h-9">
      {waiting === 0 ? "No leave or HR requests wait in Approvals" : `${waiting} leave or HR request${waiting === 1 ? "" : "s"} wait in Approvals`}
      <ArrowRight aria-hidden className="size-4" />
    </Link>
  );
}

export function MyTeamPage() {
  const q = useQuery({ queryKey: ["ess", "team"], queryFn: essApi.team, retry: false });
  const t = q.data;
  const pending = t ? t.pending_timesheets.length + t.pending_flex.length : 0;
  return (
    <div className={`flex flex-col gap-6 ${TOUCH}`}>
      <PageHeader
        title="My team"
        description="The people who report to you: their hours, leave and what waits for your decision. Pay is never shown here."
      />
      {q.isPending && (
        <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading your team">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-32 w-full" />
        </div>
      )}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {t && (
        <>
          <Section id="team-decisions" title="Waiting for your decision" description={`Hours and flexible work for ${t.members.length} ${t.members.length === 1 ? "person" : "people"}.`} index={0}>
            {pending === 0 ? <p className="t-body text-muted">Nothing is waiting for you.</p> : <PendingDecisions sheets={t.pending_timesheets} flex={t.pending_flex} />}
            <ApprovalsLink />
          </Section>
          <Section id="team-calendar" title="Away and flexible days" description={`Recorded absences and approved flexible work, ${weekRange(t.window_start, t.window_end)}. Sickness shows only as absent.`} index={1}>
            <TeamCalendar events={t.calendar} from={t.window_start} to={t.window_end} />
          </Section>
          <Section id="team-people" title="Your team" description={`Week ${t.week}, ${weekRange(t.week_start, t.week_end)}.`} index={2}>
            {t.members.length === 0 ? (
              <EmptyState title="No one reports to you yet">When HR assigns people to you, they appear here.</EmptyState>
            ) : (
              <TeamList members={t.members} />
            )}
          </Section>
        </>
      )}
    </div>
  );
}
