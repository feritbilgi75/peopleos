import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /hr/bank-changes (MODULE1_PLAN.md 3.5). Placeholder: WP-1d replaces this file. */
export function BankChangesPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Bank account changes" description="Review requested bank account changes." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1d.
      </EmptyState>
    </div>
  );
}
