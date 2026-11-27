import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics/forecast (MODULE3_PLAN.md 3.2). Placeholder: WP-3e replaces this file. */
export function ForecastPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Forecast" description="Headcount and cost forecasts with saved runs." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
