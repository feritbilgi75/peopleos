import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /people/new (MODULE1_PLAN.md 3.1). Placeholder: WP-1a replaces this file. */
export function HirePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Hire an employee" description="Create an employee record with contract and position." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1a.
      </EmptyState>
    </div>
  );
}
