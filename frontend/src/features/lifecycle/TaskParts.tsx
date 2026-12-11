import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { useToast } from "@/components/ui/Toast";
import { lifecycleApi, type LifecycleTask, type TaskStatus } from "@/services/talent/lifecycle";
import { AccessBadge, FileList } from "./AccessAndFiles";
import { CATEGORY_LABEL, FormMessage, NoteDialog, PersonPicker, TaskStatusPill, errorText, formatDate, useRefresh } from "./shared";

type Ask = { status: TaskStatus; title: string; label: string; hint?: string; confirm: string; minLength: number };

const accessTask = (t: LifecycleTask) => t.category === "access_grant" || t.category === "access_revoke";

function asks(t: LifecycleTask): Record<"done" | "blocked", Ask> {
  return {
    done: {
      status: "done",
      title: accessTask(t) ? "Confirm the access change" : "Mark as done",
      label: accessTask(t) ? "Proof" : "Note (optional)",
      hint: accessTask(t) ? "Say what was done and where it can be checked, for example a ticket number." : undefined,
      confirm: "Mark as done",
      minLength: accessTask(t) ? 3 : 0,
    },
    blocked: {
      status: "blocked",
      title: "Mark as blocked",
      label: "What is in the way?",
      confirm: "Mark as blocked",
      minLength: 1,
    },
  };
}

/** Done, blocked and reopen buttons for one task. The server decides who may press them. */
export function TaskActions({ task }: { task: LifecycleTask }) {
  const toast = useToast();
  const refresh = useRefresh();
  const [ask, setAsk] = useState<Ask | null>(null);
  const [error, setError] = useState<string | null>(null);
  const move = useMutation({
    mutationFn: (v: { status: TaskStatus; note: string }) => lifecycleApi.setTaskStatus(task.id, v.status, v.note),
    onSuccess: (_t, v) => {
      setAsk(null);
      setError(null);
      refresh();
      toast({ tone: "success", title: v.status === "done" ? "Task done" : v.status === "open" ? "Task reopened" : "Task blocked" });
    },
    onError: (e) => setError(errorText(e)),
  });
  if (!task.can_update) return null;
  const forms = asks(task);
  return (
    <>
      <span className="inline-flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" aria-label={`Mark ${task.title} as done`} onClick={() => { setError(null); setAsk(forms.done); }}>
          Done
        </Button>
        {task.status === "blocked" ? (
          <Button size="sm" variant="ghost" loading={move.isPending} aria-label={`Reopen ${task.title}`} onClick={() => move.mutate({ status: "open", note: "" })}>
            Reopen
          </Button>
        ) : (
          <Button size="sm" variant="ghost" aria-label={`Mark ${task.title} as blocked`} onClick={() => { setError(null); setAsk(forms.blocked); }}>
            Blocked
          </Button>
        )}
      </span>
      {ask && (
        <NoteDialog
          open
          onOpenChange={(o) => !o && setAsk(null)}
          title={ask.title}
          description={task.title}
          label={ask.label}
          hint={ask.hint}
          confirmLabel={ask.confirm}
          minLength={ask.minLength}
          busy={move.isPending}
          error={error}
          onSubmit={(note) => move.mutate({ status: ask.status, note })}
        />
      )}
    </>
  );
}

/** HR sends a task to a person or back to the HR team. */
export function AssignDialog({ task, onClose }: { task: LifecycleTask; onClose: () => void }) {
  const toast = useToast();
  const refresh = useRefresh();
  const [person, setPerson] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const assign = useMutation({
    mutationFn: (id: number | null) => lifecycleApi.assignTask(task.id, id),
    onSuccess: (t) => {
      refresh();
      toast({ tone: "success", title: "Task assigned", body: `${t.title} now belongs to ${t.assignee_name}.` });
      onClose();
    },
    onError: (e) => setError(errorText(e)),
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Assign task"
      description={task.title}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant="secondary" loading={assign.isPending} onClick={() => assign.mutate(null)}>Send to HR team</Button>
          <Button loading={assign.isPending} disabled={person === null} onClick={() => assign.mutate(person)}>Assign</Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <PersonPicker value={person} onChange={setPerson} label="Assignee" />
        {error && <FormMessage>{error}</FormMessage>}
      </div>
    </Dialog>
  );
}

/** One task line. Callers key it by id and status, so it settles in again when the status changes. */
export function TaskLine({
  task,
  context,
  onAssign,
}: {
  task: LifecycleTask;
  context?: React.ReactNode;
  onAssign?: (t: LifecycleTask) => void;
}) {
  return (
    <li className="enter flex flex-wrap items-start justify-between gap-x-4 gap-y-2 py-3">
      <div className="min-w-0 basis-full sm:basis-0 sm:flex-1">
        <p className="font-[550]">{task.title}</p>
        <p className="t-small text-muted">
          {CATEGORY_LABEL[task.category] ?? task.category}
          {task.system_name ? `: ${task.system_name}` : ""} · Due {formatDate(task.due_date)}
          {context ? <> · {context}</> : null}
        </p>
        {task.note && <p className="t-small text-ink">Note: {task.note}</p>}
        <FileList files={task.files ?? []} target={{ kind: "task", id: task.id }} canAttach={!!task.can_attach} label={task.title} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {task.access_request && <AccessBadge request={task.access_request} title={task.title} />}
        <TaskStatusPill task={task} />
        <TaskActions task={task} />
        {onAssign && task.can_update && (
          <Button size="sm" variant="ghost" aria-label={`Assign ${task.title}`} onClick={() => onAssign(task)}>
            Assign
          </Button>
        )}
      </div>
    </li>
  );
}
