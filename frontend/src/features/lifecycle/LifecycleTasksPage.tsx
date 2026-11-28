import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { PageHeader } from "@/components/ui/Page";
import { Segmented } from "@/components/ui/Fields";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { lifecycleApi, type CaseKind } from "@/services/talent/lifecycle";
import { TaskLine } from "./TaskParts";
import { KEY, KIND_LABEL } from "./shared";

/** /lifecycle/tasks: tasks that belong to you, or to the HR team when you are in it. */
export function LifecycleTasksPage() {
  const [scope, setScope] = useState<"open" | "all">("open");
  const tasks = useQuery({
    queryKey: [...KEY, "mine", scope],
    queryFn: () => lifecycleApi.myTasks(scope === "all"),
  });
  const open = tasks.data?.filter((t) => t.task.status === "open" || t.task.status === "blocked").length ?? 0;
  const late = tasks.data?.filter((t) => t.task.overdue).length ?? 0;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="My tasks"
        description="Onboarding and offboarding tasks that wait for you. Tasks for the HR team show up for every HR user."
      />
      <div className="enter flex flex-wrap items-center gap-4">
        <Segmented
          label="Which tasks"
          value={scope}
          onChange={setScope}
          options={[
            { value: "open", label: "Open" },
            { value: "all", label: "All" },
          ]}
        />
        {tasks.data && (
          <p className="t-small text-muted" aria-live="polite">
            {open === 0 ? "Nothing waits for you." : `${open} open${late ? `, ${late} overdue` : ""}.`}
          </p>
        )}
      </div>
      {tasks.isError && <ErrorState error={tasks.error} onRetry={() => void tasks.refetch()} />}
      {tasks.isPending && <Skeleton className="h-40 w-full" />}
      {tasks.data && tasks.data.length === 0 && (
        <EmptyState title={scope === "open" ? "No open tasks" : "No tasks yet"}>
          When a joiner or leaver case is approved, the tasks for you appear here.
        </EmptyState>
      )}
      {tasks.data && tasks.data.length > 0 && (
        <ul className="enter flex flex-col divide-y divide-line rounded-md border border-line bg-surface px-4" aria-label="Tasks">
          {tasks.data.map((t) => (
            <TaskLine
              key={`${t.task.id}-${t.task.status}`}
              task={t.task}
              context={
                <>
                  <Link className="underline" to={`/lifecycle/${t.case_id}`}>
                    {KIND_LABEL[t.case_kind as CaseKind]}: {t.person_name}
                  </Link>
                  {t.for_hr_group ? " · HR team" : ""}
                </>
              }
            />
          ))}
        </ul>
      )}
    </div>
  );
}
