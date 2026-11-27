import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /learning/me (MODULE2_PLAN.md 3.4). Placeholder: WP-2d replaces this file. */
export function MyLearningPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="My learning" description="Your enrolments, completions and skill levels." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2d.
      </EmptyState>
    </div>
  );
}
