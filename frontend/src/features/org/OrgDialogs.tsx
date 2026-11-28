import { useId, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/services/api";
import {
  orgApi,
  type DepartmentChange,
  type OrgDepartment,
  type OrgPosition,
  type PositionChange,
  type PositionStatus,
} from "@/services/hr/org";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { PersonPicker, type PickedPerson } from "./PersonPicker";
import { descendantIds, fte, indentLabel, statusLabel } from "./org-utils";

/** Runs a write, refreshes every org query, tells the user, and closes the dialog. */
function useOrgWrite(fn: () => Promise<unknown>, done: string, close: () => void) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["org"] });
      toast({ tone: "success", title: done });
      close();
    },
  });
}

function FormError({ error }: { error: unknown }) {
  if (!error) return null;
  const e = error instanceof ApiError ? error : null;
  return (
    <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 t-small text-danger">
      {e?.message ?? "Something went wrong. Try again."}
    </p>
  );
}

const fieldError = (error: unknown, field: string) =>
  error instanceof ApiError && error.field === field ? error.message : undefined;

function Actions({ formId, busy, label, onCancel }: { formId: string; busy: boolean; label: string; onCancel: () => void }) {
  return (
    <>
      <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
      <Button type="submit" form={formId} loading={busy}>{label}</Button>
    </>
  );
}

// ---------------------------------------------------------------------------------------

export type DepartmentMode = { kind: "create"; parentId?: number } | { kind: "edit"; department: OrgDepartment };

interface DepartmentDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: DepartmentMode;
  nodes: OrgDepartment[];
}

/** The form mounts only while open, so its fields start from the record each time. */
export function DepartmentDialog(props: DepartmentDialogProps) {
  return props.open ? <DepartmentForm {...props} /> : null;
}

function DepartmentForm({ open, onOpenChange, mode, nodes }: DepartmentDialogProps) {
  const formId = useId();
  const editing = mode.kind === "edit" ? mode.department : null;
  const [name, setName] = useState(editing?.name ?? "");
  const [code, setCode] = useState(editing?.code ?? "");
  const [parent, setParent] = useState(
    String(editing ? (editing.parent_id ?? "") : mode.kind === "create" ? (mode.parentId ?? "") : ""),
  );
  const [head, setHead] = useState<PickedPerson | null>(
    editing?.head_employee_id ? { id: editing.head_employee_id, name: editing.head_name ?? "Current head" } : null,
  );

  const m = useOrgWrite(
    () => {
      const parentId = parent ? Number(parent) : null;
      if (!editing) {
        return orgApi.createDepartment({ code, name, parent_id: parentId, head_employee_id: head?.id ?? null });
      }
      const change: DepartmentChange = {};
      if (name !== editing.name) change.name = name;
      if (parentId !== editing.parent_id) change.parent_id = parentId;
      if ((head?.id ?? null) !== editing.head_employee_id) change.head_employee_id = head?.id ?? null;
      return orgApi.updateDepartment(editing.id, change);
    },
    editing ? "Department updated" : "Department created",
    () => onOpenChange(false),
  );

  // A department cannot move under itself or one of its own sub-departments.
  const blocked = editing ? new Set([editing.id, ...descendantIds(nodes, editing.id)]) : new Set<number>();
  const parentOptions = nodes
    .filter((n) => !blocked.has(n.id))
    .map((n) => ({ value: String(n.id), label: indentLabel(n.depth, n.name) }));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    m.mutate();
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? `Edit ${editing.name}` : "New department"}
      description={editing ? "Rename it, move it in the tree or change its head." : "Departments can sit under other departments."}
      footer={<Actions formId={formId} busy={m.isPending} label={editing ? "Save changes" : "Create department"} onCancel={() => onOpenChange(false)} />}
    >
      <form id={formId} onSubmit={submit} className="flex flex-col gap-4">
        <FormError error={m.error} />
        <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={120} error={fieldError(m.error, "name")} />
        {!editing && (
          <TextField
            label="Code"
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            required
            minLength={2}
            maxLength={16}
            hint="Short and unique, for example ENG-QA. Letters, digits, dot, dash or underscore."
            error={fieldError(m.error, "code")}
          />
        )}
        <SelectField
          label="Parent department"
          value={parent}
          onChange={(e) => setParent(e.target.value)}
          placeholder="None (top level)"
          options={parentOptions}
          error={fieldError(m.error, "parent_id")}
        />
        <PersonPicker
          label="Head of department"
          value={head}
          onChange={setHead}
          hint="The head must be an active employee. Heads see the headcount of their department."
          emptyLabel="No head set"
        />
        {fieldError(m.error, "head_employee_id") && (
          <p role="alert" className="t-small text-danger">{fieldError(m.error, "head_employee_id")}</p>
        )}
      </form>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------------------

export type PositionMode = { kind: "create"; departmentId?: number } | { kind: "edit"; position: OrgPosition };

interface PositionDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: PositionMode;
  nodes: OrgDepartment[];
  positions: OrgPosition[];
}

export function PositionDialog(props: PositionDialogProps) {
  return props.open ? <PositionForm {...props} /> : null;
}

function PositionForm({ open, onOpenChange, mode, nodes, positions }: PositionDialogProps) {
  const formId = useId();
  const editing = mode.kind === "edit" ? mode.position : null;
  const [code, setCode] = useState(editing?.code ?? "");
  const [title, setTitle] = useState(editing?.title ?? "");
  const [dept, setDept] = useState(
    String(editing?.department_id ?? (mode.kind === "create" ? (mode.departmentId ?? "") : "")),
  );
  const [grade, setGrade] = useState(editing?.pay_grade ?? "");
  const [budget, setBudget] = useState(String(editing?.budgeted_fte ?? 1));
  const [reportsTo, setReportsTo] = useState(String(editing?.reports_to_position_id ?? ""));
  const [status, setStatus] = useState<PositionStatus>(editing?.status ?? "active");

  const m = useOrgWrite(
    () => {
      const reports = reportsTo ? Number(reportsTo) : null;
      if (!editing) {
        return orgApi.createPosition({
          code, title, department_id: Number(dept), pay_grade: grade, budgeted_fte: budget, reports_to_position_id: reports,
        });
      }
      const change: PositionChange = {};
      if (title !== editing.title) change.title = title;
      if (grade !== editing.pay_grade) change.pay_grade = grade;
      if (Number(budget) !== editing.budgeted_fte) change.budgeted_fte = budget;
      if (status !== editing.status) change.status = status;
      if (reports !== editing.reports_to_position_id) change.reports_to_position_id = reports;
      return orgApi.updatePosition(editing.id, change);
    },
    editing ? "Position updated" : "Position created",
    () => onOpenChange(false),
  );

  const reportOptions = positions
    .filter((p) => p.id !== editing?.id)
    .map((p) => ({ value: String(p.id), label: `${p.code} · ${p.title}` }));

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? `Edit ${editing.code}` : "New position"}
      description="A position is one budgeted seat. People are assigned to it from the org chart."
      footer={<Actions formId={formId} busy={m.isPending} label={editing ? "Save changes" : "Create position"} onCancel={() => onOpenChange(false)} />}
    >
      <form id={formId} onSubmit={(e) => { e.preventDefault(); m.mutate(); }} className="flex flex-col gap-4">
        <FormError error={m.error} />
        {!editing && (
          <TextField label="Code" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} required minLength={2} maxLength={24} hint="Unique, for example ENG-07." error={fieldError(m.error, "code")} />
        )}
        <TextField label="Title" value={title} onChange={(e) => setTitle(e.target.value)} required minLength={2} maxLength={120} />
        {!editing && (
          <SelectField
            label="Department"
            value={dept}
            onChange={(e) => setDept(e.target.value)}
            placeholder="Choose a department"
            required
            options={nodes.map((n) => ({ value: String(n.id), label: indentLabel(n.depth, n.name) }))}
            error={fieldError(m.error, "department_id")}
          />
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Pay grade" value={grade} onChange={(e) => setGrade(e.target.value)} required maxLength={8} hint="For example E3." />
          <TextField
            label="Budgeted FTE"
            type="number"
            inputMode="decimal"
            min={0.5}
            max={50}
            step={0.5}
            value={budget}
            onChange={(e) => setBudget(e.target.value)}
            required
            hint="Full-time seats. 0.5 is a half seat."
            error={fieldError(m.error, "budgeted_fte")}
          />
        </div>
        <SelectField
          label="Reports to position"
          value={reportsTo}
          onChange={(e) => setReportsTo(e.target.value)}
          placeholder="None"
          options={reportOptions}
          error={fieldError(m.error, "reports_to_position_id")}
        />
        {editing && (
          <SelectField
            label="Status"
            value={status}
            onChange={(e) => setStatus(e.target.value as PositionStatus)}
            options={(["active", "frozen", "closed"] as const).map((s) => ({ value: s, label: statusLabel[s] }))}
            hint="Frozen positions keep their budget but cannot be filled. Closed positions leave the budget and must be empty."
          />
        )}
      </form>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------------------

interface ManagerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  employeeId: number;
  employeeName: string;
  current: PickedPerson | null;
}

export function ManagerDialog(props: ManagerDialogProps) {
  return props.open ? <ManagerForm {...props} /> : null;
}

function ManagerForm({ open, onOpenChange, employeeId, employeeName, current }: ManagerDialogProps) {
  const formId = useId();
  const [manager, setManager] = useState<PickedPerson | null>(current);
  const m = useOrgWrite(
    () => orgApi.changeManager(employeeId, manager?.id ?? null),
    "Reporting line updated",
    () => onOpenChange(false),
  );
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Change manager of ${employeeName}`}
      description="Approvals and team views follow the new line straight away."
      footer={<Actions formId={formId} busy={m.isPending} label="Save reporting line" onCancel={() => onOpenChange(false)} />}
    >
      <form id={formId} onSubmit={(e) => { e.preventDefault(); m.mutate(); }} className="flex flex-col gap-4">
        <FormError error={m.error} />
        <PersonPicker
          label="New manager"
          value={manager}
          onChange={setManager}
          excludeId={employeeId}
          hint="Choose an active employee who does not report to this person."
          emptyLabel="No manager (top of the organisation)"
        />
      </form>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------------------

interface AssignDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  employeeId: number;
  employeeName: string;
}

export function AssignPositionDialog(props: AssignDialogProps) {
  return props.open ? <AssignForm {...props} /> : null;
}

function AssignForm({ open, onOpenChange, employeeId, employeeName }: AssignDialogProps) {
  const formId = useId();
  const [position, setPosition] = useState("");
  const [override, setOverride] = useState(false);
  const list = useQuery({
    queryKey: ["org", "positions", "assignable"],
    queryFn: () => orgApi.positions({ status: "active" }),
  });

  const m = useOrgWrite(
    () => orgApi.assignPosition(employeeId, position === "none" ? null : Number(position), override),
    "Position assigned",
    () => onOpenChange(false),
  );
  const overBudget = m.error instanceof ApiError && m.error.code === "over_budget";

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Assign a position to ${employeeName}`}
      description="Moving to a position in another department moves the person too."
      footer={<Actions formId={formId} busy={m.isPending} label="Assign position" onCancel={() => onOpenChange(false)} />}
    >
      <form id={formId} onSubmit={(e) => { e.preventDefault(); m.mutate(); }} className="flex flex-col gap-4">
        <FormError error={m.error} />
        {list.isError && <p role="alert" className="t-small text-danger">Positions did not load. Close this dialog and try again.</p>}
        <SelectField
          label="Position"
          value={position}
          onChange={(e) => { setPosition(e.target.value); setOverride(false); }}
          placeholder="Choose a position"
          required
          options={[
            ...(list.data ?? []).map((p) => ({
              value: String(p.id),
              label: `${p.code} · ${p.title} (${p.department_name}), ${fte(p.open_fte)} open`,
            })),
            { value: "none", label: "No position (remove the current one)" },
          ]}
          hint="Only active positions are listed."
        />
        {overBudget && (
          <label className="flex items-start gap-2 t-small">
            <input type="checkbox" className="mt-1 size-4" checked={override} onChange={(e) => setOverride(e.target.checked)} />
            <span>Assign anyway. This goes over budget and is recorded in the audit log.</span>
          </label>
        )}
      </form>
    </Dialog>
  );
}
