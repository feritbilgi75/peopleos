import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics/scenarios/new (MODULE3_PLAN.md 3.5). Placeholder: WP-3e replaces this file. */
export function ScenarioEditorPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="New scenario" description="Set levers and see the effect on headcount and cost." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
