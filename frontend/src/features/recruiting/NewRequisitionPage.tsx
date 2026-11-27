import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /recruiting/requisitions/new (MODULE2_PLAN.md 3.1). Placeholder: WP-2a replaces this file. */
export function NewRequisitionPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="New requisition" description="Request a new hire for a position." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2a.
      </EmptyState>
    </div>
  );
}
