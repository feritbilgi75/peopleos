import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /learning/certifications (MODULE2_PLAN.md 3.4). Placeholder: WP-2d replaces this file. */
export function CertificationsPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Certifications" description="Certifications and their expiry dates." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2d.
      </EmptyState>
    </div>
  );
}
