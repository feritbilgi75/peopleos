import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /recruiting/interviews (MODULE2_PLAN.md 3.1). Placeholder: WP-2a replaces this file. */
export function InterviewsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Interviews" description="Interview panels you sit on and your feedback." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2a.
      </EmptyState>
    </div>
  );
}
