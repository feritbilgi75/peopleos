import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /analytics/skills/employees/:id (MODULE3_PLAN.md 3.4). Placeholder: WP-3e replaces this file. */
export function EmployeeMatchesPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Role matches" description="Role matches and courses for one employee." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-3e.
      </EmptyState>
    </div>
  );
}
