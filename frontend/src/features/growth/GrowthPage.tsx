import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import { api } from "@/services/api";
import { SelectField, Segmented } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { ScoreBreakdown } from "./ScoreBreakdown";
import { HiringShortlist, TeamAllocation } from "./Staffing";

type View = "mine" | "hiring" | "allocation";

const HEADERS: Record<View, { title: string; description: string }> = {
  mine: { title: "My skills", description: "Your assessed skill levels, and how they compare with a role you might grow into. Only you see this comparison; nothing is saved." },
  hiring: { title: "Hiring shortlist", description: "Open applications ranked by the CV screening score from Recruiting, with the reasons. It is a suggestion; people decide who moves on." },
  allocation: { title: "Team allocation", description: "Teams short of a skill, and teams with spare people at that level. Counts only, no names and no pay. People decide." },
};

export function GrowthPage() {
  const { can } = useAuth();
  const [view, setView] = useState<View>("mine");
  const options: { value: View; label: string }[] = [
    { value: "mine", label: "My skills" },
    ...(can("talent:recommend") ? [{ value: "hiring" as const, label: "Hiring shortlist" }] : []),
    ...(can("talent:recommend") && can("employee:read:all") ? [{ value: "allocation" as const, label: "Team allocation" }] : []),
  ];
  const header = HEADERS[view];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={header.title} description={header.description}
        actions={options.length > 1 ? <Segmented label="Growth view" value={view} onChange={setView} options={options} /> : undefined} />
      {view === "mine" && <MySkills />}
      {view === "hiring" && <div className="enter"><HiringShortlist /></div>}
      {view === "allocation" && <div className="enter"><TeamAllocation /></div>}
    </div>
  );
}

function MySkills() {
  const skills = useQuery({ queryKey: ["my-skills"], queryFn: api.mySkills });
  const roles = useQuery({ queryKey: ["role-profiles"], queryFn: api.roleProfiles });
  const [role, setRole] = useState("");
  const analysis = useQuery({ queryKey: ["my-analysis", role], queryFn: () => api.myAnalysis(role), enabled: !!role });
  return (
    <>
      <div className="grid gap-8 lg:grid-cols-[320px_minmax(0,1fr)]">
        <Panel title="Assessed skills" description="Synthetic assessment data for the demo.">
          {skills.isPending && <Skeleton className="h-32 w-full" />}
          {skills.isError && <ErrorState error={skills.error} onRetry={() => skills.refetch()} />}
          {skills.data?.length === 0 && <EmptyState title="No skills assessed yet">Your skill levels appear here once an assessment is recorded for you.</EmptyState>}
          <ul className="flex flex-col gap-2">
            {skills.data?.map((s) => (
              <li key={s.skill_key} className="flex items-center justify-between gap-3">
                <span className="t-small">{s.skill_name}</span>
                <span className="inline-flex gap-1" role="img" aria-label={`Level ${s.level} of 5`}>
                  {[1, 2, 3, 4, 5].map((n) => <span key={n} className={`size-2.5 rounded-full ${n <= s.level ? "bg-accent" : "bg-sunken"}`} />)}
                </span>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Compare with a role">
          <div className="flex flex-col gap-5">
            <SelectField label="Role profile" value={role} onChange={(e) => setRole(e.target.value)} placeholder="Choose a role"
              options={(roles.data ?? []).map((r) => ({ value: r.key, label: r.title }))} className="max-w-sm" />
            {!role && <EmptyState title="Pick a role to see your gaps">You'll get a score out of 100, the points behind it and training that closes each gap.</EmptyState>}
            {analysis.isPending && role && <Skeleton className="h-48 w-full" />}
            {analysis.isError && <ErrorState error={analysis.error} />}
            {analysis.data && <ScoreBreakdown a={analysis.data} />}
          </div>
        </Panel>
      </div>
    </>
  );
}
