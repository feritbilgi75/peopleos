import { PageHeader } from "@/components/ui/Page";
import { EmptyState } from "@/components/ui/States";

/** /admin/courses (MODULE2_PLAN.md 3.4). Placeholder: WP-2d replaces this file. */
export function CoursesAdminPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Courses" description="Maintain the course catalogue." />
      <EmptyState title="This screen is under construction in this build">
        The server already checks who may open it. The working screen arrives with WP-2d.
      </EmptyState>
    </div>
  );
}
