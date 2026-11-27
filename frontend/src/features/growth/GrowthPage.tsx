import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { ScoreBreakdown } from "./ScoreBreakdown";

export function GrowthPage() {
  const skills = useQuery({ queryKey: ["my-skills"], queryFn: api.mySkills });
  const roles = useQuery({ queryKey: ["role-profiles"], queryFn: api.roleProfiles });
  const [role, setRole] = useState("");
  const analysis = useQuery({ queryKey: ["my-analysis", role], queryFn: () => api.myAnalysis(role), enabled: !!role });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="My skills" description="Your assessed skill levels, and how they compare with a role you might grow into. Only you see this comparison; nothing is saved." />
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
    </div>
  );
}
