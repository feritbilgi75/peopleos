import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /lifecycle/tasks (MODULE2_PLAN.md 3.2). Placeholder: WP-2b replaces this file. */
export function LifecycleTasksPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="My tasks" description="Onboarding and offboarding tasks assigned to you." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2b.
      </EmptyState>
    </div>
  );
}
