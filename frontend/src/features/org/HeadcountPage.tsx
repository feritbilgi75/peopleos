import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /org/headcount (MODULE1_PLAN.md 3.2). Placeholder: WP-1b replaces this file. */
export function HeadcountPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Headcount" description="Budgeted, filled and open FTE per department." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1b.
      </EmptyState>
    </div>
  );
}
