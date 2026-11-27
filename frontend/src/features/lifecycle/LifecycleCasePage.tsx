import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /lifecycle/:id (MODULE2_PLAN.md 3.2). Placeholder: WP-2b replaces this file. */
export function LifecycleCasePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Case" description="One onboarding or offboarding case with tasks and documents." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2b.
      </EmptyState>
    </div>
  );
}
