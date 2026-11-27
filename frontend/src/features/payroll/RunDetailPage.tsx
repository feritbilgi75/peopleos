import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /payroll/runs/:id (MODULE1_PLAN.md 3.4). Placeholder: WP-1d replaces this file. */
export function RunDetailPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Payroll run" description="Payslips of one run, with approval." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1d.
      </EmptyState>
    </div>
  );
}
