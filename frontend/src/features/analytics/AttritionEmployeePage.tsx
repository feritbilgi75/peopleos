import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics/attrition/:employeeId (MODULE3_PLAN.md 3.3). Placeholder: WP-3e replaces this file. */
export function AttritionEmployeePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Attrition risk" description="One score, its factors and human review notes." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
