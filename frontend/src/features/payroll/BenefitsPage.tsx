import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /payroll/benefits (MODULE1_PLAN.md 3.4). Placeholder: WP-1d replaces this file. */
export function BenefitsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Benefits" description="Benefit plans and enrolments." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1d.
      </EmptyState>
    </div>
  );
}
