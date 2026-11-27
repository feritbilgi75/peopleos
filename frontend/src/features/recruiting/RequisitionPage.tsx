import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /recruiting/requisitions/:id (MODULE2_PLAN.md 3.1). Placeholder: WP-2a replaces this file. */
export function RequisitionPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Requisition" description="One requisition with its applications." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2a.
      </EmptyState>
    </div>
  );
}
