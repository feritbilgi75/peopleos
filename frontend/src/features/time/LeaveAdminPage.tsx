import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /hr/leave-admin (MODULE1_PLAN.md 3.3). Placeholder: WP-1c replaces this file. */
export function LeaveAdminPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Leave administration" description="Adjust balances and run the yearly entitlement." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1c.
      </EmptyState>
    </div>
  );
}
