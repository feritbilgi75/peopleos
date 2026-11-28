import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { performanceApi, type Goal, type GoalChanges, type GoalInput } from "@/services/talent/performance";
import { describeMeasure } from "./GoalTree";
import { FormMessage, GOAL_STATUS, KIND_LABEL, ProgressBar, Status, errorText, formatDate, formatPercent, formatValue } from "./shared";

/** After a change, every goal view is stale: the tree and each open history. */
function useRefreshGoals() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["performance", "goals"] });
    void qc.invalidateQueries({ queryKey: ["performance", "goal"] });
  };
}

/** Empty text is "no number"; anything else must parse to a finite number. */
const toNumber = (text: string): number | null => {
  if (text.trim() === "") return null;
  const n = Number(text);
  return Number.isFinite(n) ? n : null;
};

type Kind = GoalInput["kind"];
type OwnerKind = GoalInput["owner_kind"];

const KIND_OPTIONS = [
  { value: "objective", label: "Objective" },
  { value: "key_result", label: "Key result" },
  { value: "kpi", label: "KPI" },
];

/** Add a goal. HR can also set company and department goals. */
export function GoalFormDialog({
  cycleId,
  nodes,
  canManage,
  onClose,
}: {
  cycleId: number;
  nodes: Goal[];
  canManage: boolean;
  onClose: () => void;
}) {
  const toast = useToast();
  const refresh = useRefreshGoals();
  const [kind, setKind] = useState<Kind>("objective");
  const [ownerKind, setOwnerKind] = useState<OwnerKind>("person");
  const [departmentId, setDepartmentId] = useState("");
  const [parentId, setParentId] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [unit, setUnit] = useState("");
  const [baseline, setBaseline] = useState("0");
  const [target, setTarget] = useState("");
  const [weight, setWeight] = useState("1");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const departments = useQuery({
    queryKey: ["performance", "departments"],
    queryFn: api.departments,
    enabled: canManage && ownerKind === "department",
  });
  const create = useMutation({
    mutationFn: performanceApi.createGoal,
    onSuccess: () => {
      refresh();
      toast({ tone: "success", title: "Goal added", body: title.trim() });
      onClose();
    },
  });

  const measured = kind !== "objective";
  const parents = nodes.filter((n) => n.kind === "objective" && n.status !== "dropped");

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const next: Record<string, string> = {};
    const t = title.trim();
    const w = toNumber(weight);
    const base = toNumber(baseline);
    const goal = toNumber(target);
    if (t.length < 3) next.title = "Write a title of at least 3 characters.";
    if (kind === "key_result" && parentId === "") next.parent = "A key result needs a parent objective.";
    if (ownerKind === "department" && departmentId === "") next.department = "Choose a department.";
    if (w === null || w <= 0) next.weight = "Enter a weight above zero.";
    if (measured) {
      if (base === null) next.baseline = "Enter the start value.";
      if (goal === null) next.target = "Enter a target.";
      else if (base !== null && goal === base) next.target = "The target must differ from the start value.";
    }
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    create.mutate({
      cycle_id: cycleId,
      kind,
      owner_kind: ownerKind,
      owner_department_id: ownerKind === "department" ? Number(departmentId) : undefined,
      parent_goal_id: parentId === "" ? undefined : Number(parentId),
      title: t,
      description: description.trim() || undefined,
      weight: w ?? 1,
      ...(measured ? { unit: unit.trim() || undefined, baseline: base, target: goal } : {}),
    });
  };

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Add goal"
      description="Objectives hold key results. A KPI can stand alone."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="goal-form" loading={create.isPending}>Save goal</Button>
        </>
      }
    >
      <form id="goal-form" noValidate onSubmit={submit} className="enter flex flex-col gap-4">
        <SelectField label="Type" value={kind} onChange={(e) => setKind(e.target.value as Kind)} options={KIND_OPTIONS} />
        {canManage && (
          <SelectField
            label="Owner"
            value={ownerKind}
            onChange={(e) => setOwnerKind(e.target.value as OwnerKind)}
            options={[
              { value: "person", label: "Me" },
              { value: "department", label: "Department" },
              { value: "company", label: "Company" },
            ]}
          />
        )}
        {canManage && ownerKind === "department" && (
          <SelectField
            label="Department"
            value={departmentId}
            onChange={(e) => setDepartmentId(e.target.value)}
            placeholder={departments.isPending ? "Loading departments" : "Choose a department"}
            options={(departments.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))}
            error={errors.department}
          />
        )}
        <TextField label="Title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} error={errors.title} />
        <TextAreaField
          label="Description (optional)"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          maxLength={500}
          rows={3}
        />
        <SelectField
          label={kind === "key_result" ? "Parent objective" : "Parent objective (optional)"}
          value={parentId}
          onChange={(e) => setParentId(e.target.value)}
          placeholder={kind === "key_result" ? "Choose an objective" : "None"}
          options={parents.map((p) => ({ value: String(p.id), label: `${p.title} (${p.owner_name})` }))}
          error={errors.parent}
        />
        {measured && (
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField label="Unit (optional)" value={unit} onChange={(e) => setUnit(e.target.value)} maxLength={16} hint="For example hires or %." />
            <TextField
              label="Start value"
              type="number"
              step="any"
              inputMode="decimal"
              value={baseline}
              onChange={(e) => setBaseline(e.target.value)}
              error={errors.baseline}
            />
            <TextField
              label="Target"
              type="number"
              step="any"
              inputMode="decimal"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              error={errors.target}
            />
          </div>
        )}
        <TextField
          label="Weight"
          type="number"
          step="any"
          inputMode="decimal"
          className="max-w-40"
          value={weight}
          onChange={(e) => setWeight(e.target.value)}
          hint="How much it counts next to its siblings."
          error={errors.weight}
        />
        {create.isError && <FormMessage>{errorText(create.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

/** Record a new value for a goal, with an optional note. */
export function CheckinDialog({ goal, onClose }: { goal: Goal; onClose: () => void }) {
  const toast = useToast();
  const refresh = useRefreshGoals();
  const [value, setValue] = useState("");
  const [note, setNote] = useState("");
  const parsed = toNumber(value);
  const save = useMutation({
    mutationFn: () => performanceApi.checkIn(goal.id, parsed as number, note.trim()),
    onSuccess: () => {
      refresh();
      toast({ tone: "success", title: "Check-in saved", body: goal.title });
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (parsed !== null) save.mutate();
  };
  const now = goal.current === null ? "No value recorded yet." : `Now ${formatValue(goal.current, goal.unit)}.`;
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`Check in on ${goal.title}`}
      description={goal.target === null ? now : `${now} Target ${formatValue(goal.target, goal.unit)}.`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="checkin-form" loading={save.isPending} disabled={parsed === null}>
            Save check-in
          </Button>
        </>
      }
    >
      <form id="checkin-form" noValidate onSubmit={submit} className="enter flex flex-col gap-4">
        <TextField
          label={goal.unit ? `New value (${goal.unit})` : "New value"}
          type="number"
          step="any"
          inputMode="decimal"
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        <TextAreaField label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} rows={3} />
        {save.isError && <FormMessage>{errorText(save.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

/** Change the wording, target, weight or status of a goal. Only changed fields are sent. */
export function EditGoalDialog({ goal, onClose }: { goal: Goal; onClose: () => void }) {
  const toast = useToast();
  const refresh = useRefreshGoals();
  const measured = goal.kind !== "objective";
  const [title, setTitle] = useState(goal.title);
  const [description, setDescription] = useState(goal.description ?? "");
  const [target, setTarget] = useState(goal.target === null ? "" : String(goal.target));
  const [weight, setWeight] = useState(String(goal.weight));
  const [status, setStatus] = useState(goal.status);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const changes: GoalChanges = {};
  const targetNumber = toNumber(target);
  const weightNumber = toNumber(weight);
  if (title.trim() !== goal.title) changes.title = title.trim();
  if (description.trim() !== (goal.description ?? "")) changes.description = description.trim();
  if (measured && targetNumber !== null && targetNumber !== goal.target) changes.target = targetNumber;
  if (weightNumber !== null && weightNumber !== goal.weight) changes.weight = weightNumber;
  if (status !== goal.status) changes.status = status as GoalChanges["status"];

  const save = useMutation({
    mutationFn: () => performanceApi.updateGoal(goal.id, changes),
    onSuccess: () => {
      refresh();
      toast({ tone: "success", title: "Goal updated", body: goal.title });
      onClose();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (title.trim().length < 3) next.title = "Write a title of at least 3 characters.";
    if (measured && targetNumber === null) next.target = "Enter a target.";
    if (weightNumber === null || weightNumber <= 0) next.weight = "Enter a weight above zero.";
    setErrors(next);
    if (Object.keys(next).length === 0) save.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`Edit ${goal.title}`}
      description={`${KIND_LABEL[goal.kind] ?? goal.kind} owned by ${goal.owner_name}.`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="edit-goal-form" loading={save.isPending} disabled={Object.keys(changes).length === 0}>
            Save changes
          </Button>
        </>
      }
    >
      <form id="edit-goal-form" noValidate onSubmit={submit} className="enter flex flex-col gap-4">
        <TextField label="Title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} error={errors.title} />
        <TextAreaField label="Description" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} rows={3} />
        <div className="grid gap-4 sm:grid-cols-2">
          {measured && (
            <TextField
              label={goal.unit ? `Target (${goal.unit})` : "Target"}
              type="number"
              step="any"
              inputMode="decimal"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              error={errors.target}
            />
          )}
          <TextField
            label="Weight"
            type="number"
            step="any"
            inputMode="decimal"
            value={weight}
            onChange={(e) => setWeight(e.target.value)}
            error={errors.weight}
          />
          <SelectField
            label="Status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            options={Object.entries(GOAL_STATUS).map(([value, s]) => ({ value, label: s.label }))}
          />
        </div>
        {save.isError && <FormMessage>{errorText(save.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

/** A goal and its check-ins, newest first, in a side sheet. */
export function HistoryDialog({ goal, onClose }: { goal: Goal; onClose: () => void }) {
  const q = useQuery({ queryKey: ["performance", "goal", goal.id], queryFn: () => performanceApi.goal(goal.id) });
  const current = q.data?.goal ?? goal;
  const measure = describeMeasure(current);
  const checkins = [...(q.data?.checkins ?? [])].sort((a, b) => b.at.localeCompare(a.at));
  return (
    <Dialog
      side
      open
      onOpenChange={(o) => !o && onClose()}
      title={goal.title}
      description={`${KIND_LABEL[goal.kind] ?? goal.kind} owned by ${goal.owner_name}.`}
    >
      {q.isPending && (
        <div aria-busy="true" aria-label="Loading history" className="flex flex-col gap-3">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      )}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && (
        <div className="enter flex flex-col gap-5">
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Status map={GOAL_STATUS} value={current.status} />
              <p className="t-body tabular font-[560]">{formatPercent(current.progress_pct)}</p>
            </div>
            <ProgressBar pct={current.progress_pct} label={current.title} />
            {measure && <p className="t-small tabular text-muted">{measure}</p>}
            {current.description && <p className="t-body whitespace-pre-line text-muted">{current.description}</p>}
          </div>
          <section className="flex flex-col gap-2" aria-labelledby="checkins-title">
            <h3 id="checkins-title" className="t-heading">Check-ins</h3>
            {checkins.length === 0 ? (
              <EmptyState title="No check-ins yet">A check-in records the latest value of this goal.</EmptyState>
            ) : (
              <ul className="divide-y divide-line rounded-md border border-line bg-surface" aria-label="Check-in history">
                {checkins.map((c) => (
                  <li key={c.id} className="enter flex flex-col gap-0.5 px-4 py-3">
                    <p className="flex items-baseline justify-between gap-3">
                      <span className="t-body tabular font-[560]">{formatValue(c.value, current.unit)}</span>
                      <span className="t-small text-muted">{formatDate(c.at)}</span>
                    </p>
                    {c.note && <p className="t-small text-muted">{c.note}</p>}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
    </Dialog>
  );
}
