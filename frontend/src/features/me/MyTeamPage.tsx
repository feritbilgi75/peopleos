import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /team (MODULE1_PLAN.md 3.5). Placeholder: WP-1e replaces this file. */
export function MyTeamPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="My team" description="The people who report to you." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1e.
      </EmptyState>
    </div>
  );
}
