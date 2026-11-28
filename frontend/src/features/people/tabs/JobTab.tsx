import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Pencil, UserX } from "lucide-react";
import { api } from "@/services/api";
import { hrisApi, type JobHistoryRow } from "@/services/hr/hris";
import { Button } from "@/components/ui/Button";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { Field } from "../Field";
import { CHANGE_TYPE, EMPLOYMENT_TYPE, day, label } from "../format";
import type { PickedPerson } from "../ManagerPicker";
import { EditJobDialog, TerminateDialog } from "./JobDialogs";
import type { TabContext } from "./types";

function HistoryRow({ h }: { h: JobHistoryRow }) {
  return (
    <li className="grid gap-x-6 gap-y-1 py-4 sm:grid-cols-[8.5rem_minmax(0,1fr)]">
      <p className="t-small tabular text-muted">{day(h.effective_date)}</p>
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 t-body font-[600]">
          {label(CHANGE_TYPE, h.change_type)}
          {h.termination_type && (
            <StatusPill tone="neutral">{h.termination_type === "voluntary" ? "Voluntary" : "Involuntary"}</StatusPill>
          )}
        </p>
        <p className="t-body">{h.job_title}, {h.department_name}</p>
        <p className="t-small text-muted">{`Manager: ${h.manager_name ?? "none"}`}</p>
        {h.note && <p className="mt-1 t-small text-muted">{`Note: ${h.note}`}</p>}
      </div>
    </li>
  );
}

export function JobTab({ id, file, canEdit, canTerminate }: TabContext) {
  const [dialog, setDialog] = useState<"edit" | "terminate" | null>(null);
  const history = useQuery({ queryKey: ["hris", id, "job-history"], queryFn: () => hrisApi.jobHistory(id), retry: false });
  // The file carries the manager's id only; the directory profile gives the name.
  const manager = useQuery({
    queryKey: ["employee", file.manager_id],
    queryFn: () => api.employee(file.manager_id as number),
    enabled: file.manager_id !== null,
    retry: false,
  });
  const managerName = manager.data ? `${manager.data.first_name} ${manager.data.last_name}` : null;
  const picked: PickedPerson | null =
    file.manager_id === null
      ? null
      : { id: file.manager_id, label: managerName ?? `Employee ${file.manager_id}`, detail: manager.data?.job_title };

  return (
    <div className="flex flex-col gap-10">
      <section aria-label="Current job">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="t-heading">Current job</h2>
          {(canEdit || canTerminate) && (
            <div className="flex flex-wrap gap-2">
              {canEdit && (
                <Button variant="secondary" size="sm" disabled={manager.isPending && file.manager_id !== null} onClick={() => setDialog("edit")}>
                  <Pencil aria-hidden className="size-3.5" /> Edit job
                </Button>
              )}
              {canTerminate && (
                <Button variant="secondary" size="sm" className="text-danger" onClick={() => setDialog("terminate")}>
                  <UserX aria-hidden className="size-3.5" /> Terminate employment
                </Button>
              )}
            </div>
          )}
        </div>
        <dl className="mt-2 divide-y divide-line">
          <Field label="Job title" value={file.job_title} />
          <Field label="Department" value={file.department_name} />
          <Field
            label="Manager"
            value={
              file.manager_id === null ? (
                <span className="text-muted">No manager</span>
              ) : managerName ? (
                <Link className="text-accent hover:underline" to={`/people/${file.manager_id}`}>{managerName}</Link>
              ) : manager.isPending ? (
                <Skeleton className="h-4 w-32" />
              ) : (
                <span className="text-muted">Name not available</span>
              )
            }
          />
          <Field label="Location" value={file.location} />
          {file.employment_type && <Field label="Employment type" value={label(EMPLOYMENT_TYPE, file.employment_type)} />}
        </dl>
      </section>

      <section aria-label="Job history">
        <h2 className="t-heading">Job history</h2>
        {history.isPending && <Skeleton className="mt-3 h-32 w-full" />}
        {history.isError && <div className="mt-3"><ErrorState error={history.error} onRetry={() => history.refetch()} /></div>}
        {history.data?.length === 0 && (
          <div className="mt-3">
            <EmptyState title="No job history yet">A row appears when the person is hired or their job changes.</EmptyState>
          </div>
        )}
        {history.data && history.data.length > 0 && (
          <ol className="enter mt-1 divide-y divide-line">
            {history.data.map((h) => <HistoryRow key={h.id} h={h} />)}
          </ol>
        )}
      </section>

      {dialog === "edit" && <EditJobDialog id={id} file={file} manager={picked} onClose={() => setDialog(null)} />}
      {dialog === "terminate" && <TerminateDialog id={id} file={file} onClose={() => setDialog(null)} />}
    </div>
  );
}
