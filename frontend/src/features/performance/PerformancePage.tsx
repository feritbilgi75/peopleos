import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /performance (MODULE2_PLAN.md 3.3). Placeholder: WP-2c replaces this file. */
export function PerformancePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Goals and reviews" description="Your goals, check-ins and reviews." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2c.
      </EmptyState>
    </div>
  );
}
