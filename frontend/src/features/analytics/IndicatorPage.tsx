import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics/indicators/:key (MODULE3_PLAN.md 3.1). Placeholder: WP-3e replaces this file. */
export function IndicatorPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Indicator" description="One indicator: trend and departments." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
