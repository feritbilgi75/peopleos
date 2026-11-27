import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /people/:id (MODULE1_PLAN.md 3.1). Placeholder: WP-1a replaces this file. */
export function EmployeeFilePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Employee file" description="Profile, job history, contracts, qualifications, documents and pay, by role." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1a.
      </EmptyState>
    </div>
  );
}
