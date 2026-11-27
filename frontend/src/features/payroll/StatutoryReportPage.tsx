import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /payroll/runs/:id/report (MODULE1_PLAN.md 3.4). Placeholder: WP-1d replaces this file. */
export function StatutoryReportPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Statutory summary" description="Totals of one approved run for reporting." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1d.
      </EmptyState>
    </div>
  );
}
