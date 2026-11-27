import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /time/team (MODULE1_PLAN.md 3.3). Placeholder: WP-1c replaces this file. */
export function TeamTimePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Team time" description="Review timesheets and flexible work requests of your team." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1c.
      </EmptyState>
    </div>
  );
}
