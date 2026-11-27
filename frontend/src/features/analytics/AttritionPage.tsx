import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics/attrition (MODULE3_PLAN.md 3.3). Placeholder: WP-3e replaces this file. */
export function AttritionPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Attrition" description="Model card and attrition risk by department." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
