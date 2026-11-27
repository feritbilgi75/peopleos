import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /time (MODULE1_PLAN.md 3.3). Placeholder: WP-1c replaces this file. */
export function MyTimePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="My time" description="Record your hours and send your weekly timesheet." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1c.
      </EmptyState>
    </div>
  );
}
