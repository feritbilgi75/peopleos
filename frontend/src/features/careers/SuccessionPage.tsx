import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /careers/succession (MODULE2_PLAN.md 3.5). Placeholder: WP-2e replaces this file. */
export function SuccessionPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Succession" description="Succession plans for critical positions." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2e.
      </EmptyState>
    </div>
  );
}
