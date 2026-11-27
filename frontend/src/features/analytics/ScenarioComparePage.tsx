import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics/scenarios/compare (MODULE3_PLAN.md 3.5). Placeholder: WP-3e replaces this file. */
export function ScenarioComparePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Compare scenarios" description="Two to four scenarios side by side." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
