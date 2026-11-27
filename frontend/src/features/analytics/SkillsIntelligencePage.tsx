import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics/skills (MODULE3_PLAN.md 3.4). Placeholder: WP-3e replaces this file. */
export function SkillsIntelligencePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Skills" description="Skill supply, gaps against targets and role coverage." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
