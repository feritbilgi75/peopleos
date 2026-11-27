import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics (MODULE3_PLAN.md 3.1). Placeholder: WP-3e replaces this file. */
export function IndicatorsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Workforce indicators" description="Headcount, turnover, absence, hiring and cost, with groups under five hidden." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
