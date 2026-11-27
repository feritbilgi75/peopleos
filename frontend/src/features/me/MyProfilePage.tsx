import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /me/profile (MODULE1_PLAN.md 3.5). Placeholder: WP-1e replaces this file. */
export function MyProfilePage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="My profile" description="Update your contact details and emergency contact." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-1e.
      </EmptyState>
    </div>
  );
}
