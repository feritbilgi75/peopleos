import { Plus, Trash2 } from "lucide-react";
import type { Levers } from "@/services/analytics/analytics";
import { Button } from "@/components/ui/Button";
import { SelectField } from "@/components/ui/Fields";
import { TextField } from "@/components/ui/TextField";
import { useDepartments } from "./shared";

export interface HireRow { department: string; month: string; count: string; cost: string }
export interface RestructureRow { from: string; to: string; removed: string; month: string; severance: string }
export interface RaiseRow { percent: string; scope: "all" | "department" | "pay_grade"; value: string; month: string }
export interface LeverState { hiring: HireRow[]; restructuring: RestructureRow[]; compensation: RaiseRow[] }

export const EMPTY_LEVERS: LeverState = { hiring: [], restructuring: [], compensation: [] };
export const MAX_ROWS = 50;
const MONTHS = Array.from({ length: 12 }, (_, i) => ({ value: String(i + 1), label: `Month ${i + 1}` }));

export const hasLevers = (s: LeverState) => s.hiring.length + s.restructuring.length + s.compensation.length > 0;

/** Levers from a saved scenario back into form text. */
export function fromLevers(l: Levers): LeverState {
  return {
    hiring: (l.hiring ?? []).map((h) => ({ department: String(h.department_id), month: String(h.month), count: String(h.count), cost: String(h.annual_cost_per_hire) })),
    restructuring: (l.restructuring ?? []).map((r) => ({
      from: String(r.from_department_id), to: r.to_department_id ? String(r.to_department_id) : "", removed: String(r.positions_removed ?? 0),
      month: String(r.month), severance: String(r.severance_months ?? 0),
    })),
    compensation: (l.compensation ?? []).map((c) => ({ percent: String(c.percent), scope: c.scope, value: c.scope_value ?? "", month: String(c.month) })),
  };
}

const whole = (s: string) => s.trim() !== "" && Number.isInteger(Number(s));
const num = (s: string) => s.trim() !== "" && !Number.isNaN(Number(s));

/** The limits the server enforces, checked before the request. Returns readable problems, one per row and field. */
export function validateLevers(s: LeverState): string[] {
  const out: string[] = [];
  s.hiring.forEach((h, i) => {
    const n = `Hiring row ${i + 1}`;
    if (!h.department) out.push(`${n}: choose a department.`);
    if (!whole(h.month) || +h.month < 1 || +h.month > 12) out.push(`${n}: month must be 1 to 12.`);
    if (!whole(h.count) || +h.count < 1 || +h.count > 500) out.push(`${n}: hires must be a whole number from 1 to 500.`);
    if (!num(h.cost) || +h.cost < 0) out.push(`${n}: annual cost per hire must be a number, zero or more.`);
  });
  s.restructuring.forEach((r, i) => {
    const n = `Restructuring row ${i + 1}`;
    if (!r.from) out.push(`${n}: choose the department that loses positions.`);
    if (r.to && r.to === r.from) out.push(`${n}: the two departments must differ.`);
    if (!whole(r.removed) || +r.removed < 0) out.push(`${n}: positions removed must be a whole number, zero or more.`);
    if (!whole(r.month) || +r.month < 1 || +r.month > 12) out.push(`${n}: month must be 1 to 12.`);
    if (!whole(r.severance) || +r.severance < 0 || +r.severance > 12) out.push(`${n}: severance must be 0 to 12 months.`);
  });
  s.compensation.forEach((c, i) => {
    const n = `Pay raise row ${i + 1}`;
    if (!num(c.percent) || +c.percent < 0 || +c.percent > 30) out.push(`${n}: raise must be a number from 0 to 30.`);
    if (c.scope !== "all" && !c.value.trim()) out.push(`${n}: say which ${c.scope === "department" ? "department" : "pay grade"} it covers.`);
    if (!whole(c.month) || +c.month < 1 || +c.month > 12) out.push(`${n}: month must be 1 to 12.`);
  });
  return out;
}

export function toLevers(s: LeverState): Levers {
  return {
    hiring: s.hiring.map((h) => ({ department_id: Number(h.department), month: Number(h.month), count: Number(h.count), annual_cost_per_hire: Number(h.cost) })),
    restructuring: s.restructuring.map((r) => ({
      from_department_id: Number(r.from), to_department_id: r.to ? Number(r.to) : null, positions_removed: Number(r.removed), month: Number(r.month), severance_months: Number(r.severance),
    })),
    compensation: s.compensation.map((c) => ({ percent: Number(c.percent), scope: c.scope, scope_value: c.scope === "all" ? null : c.value.trim(), month: Number(c.month) })),
  };
}

function Section({ title, hint, rows, add, addLabel, children }: { title: string; hint: string; rows: number; add: () => void; addLabel: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3" aria-label={title}>
      <div>
        <h3 className="t-heading">{title}</h3>
        <p className="t-small text-muted">{hint}</p>
      </div>
      {children}
      <Button type="button" variant="secondary" size="sm" className="w-fit" disabled={rows >= MAX_ROWS} onClick={add}>
        <Plus aria-hidden className="size-4" /> {addLabel}
      </Button>
    </section>
  );
}

function RowFrame({ label, onRemove, children }: { label: string; onRemove: () => void; children: React.ReactNode }) {
  return (
    <fieldset className="enter flex flex-col gap-3 rounded-md border border-line bg-surface p-3">
      <legend className="sr-only">{label}</legend>
      <div className="grid gap-3 sm:grid-cols-2">{children}</div>
      <Button type="button" variant="ghost" size="sm" className="w-fit" onClick={onRemove} aria-label={`Remove ${label.toLowerCase()}`}>
        <Trash2 aria-hidden className="size-4" /> Remove
      </Button>
    </fieldset>
  );
}

/** The three levers: a hiring plan, a restructuring and a pay raise. Each row is its own group of fields. */
export function LeverForm({ value, onChange }: { value: LeverState; onChange: (v: LeverState) => void }) {
  const depts = useDepartments();
  const deptOptions = (depts.data ?? []).map((d) => ({ value: String(d.id), label: d.name }));
  const patch = <K extends keyof LeverState>(k: K, i: number, p: Partial<LeverState[K][number]>) =>
    onChange({ ...value, [k]: value[k].map((r, j) => (j === i ? { ...r, ...p } : r)) });
  const drop = (k: keyof LeverState, i: number) => onChange({ ...value, [k]: value[k].filter((_, j) => j !== i) });

  return (
    <div className="flex flex-col gap-6">
      <Section title="Hiring plan" hint="Add people to a department from a month on." rows={value.hiring.length} addLabel="Add hiring row"
        add={() => onChange({ ...value, hiring: [...value.hiring, { department: "", month: "1", count: "1", cost: "" }] })}>
        {value.hiring.map((h, i) => (
          <RowFrame key={i} label={`Hiring row ${i + 1}`} onRemove={() => drop("hiring", i)}>
            <SelectField label="Department" value={h.department} placeholder="Choose" options={deptOptions} onChange={(e) => patch("hiring", i, { department: e.target.value })} />
            <SelectField label="Starts in" value={h.month} options={MONTHS} onChange={(e) => patch("hiring", i, { month: e.target.value })} />
            <TextField label="Hires" type="number" inputMode="numeric" min={1} max={500} value={h.count} onChange={(e) => patch("hiring", i, { count: e.target.value })} />
            <TextField label="Annual cost per hire" type="number" inputMode="decimal" min={0} step="any" value={h.cost} onChange={(e) => patch("hiring", i, { cost: e.target.value })} />
          </RowFrame>
        ))}
      </Section>
      <Section title="Restructuring" hint="Remove positions from a department, and optionally move people to another one." rows={value.restructuring.length} addLabel="Add restructuring row"
        add={() => onChange({ ...value, restructuring: [...value.restructuring, { from: "", to: "", removed: "0", month: "1", severance: "0" }] })}>
        {value.restructuring.map((r, i) => (
          <RowFrame key={i} label={`Restructuring row ${i + 1}`} onRemove={() => drop("restructuring", i)}>
            <SelectField label="From department" value={r.from} placeholder="Choose" options={deptOptions} onChange={(e) => patch("restructuring", i, { from: e.target.value })} />
            <SelectField label="Move people to" value={r.to} placeholder="No move, positions only" options={deptOptions} onChange={(e) => patch("restructuring", i, { to: e.target.value })} />
            <TextField label="Positions removed" type="number" inputMode="numeric" min={0} value={r.removed} onChange={(e) => patch("restructuring", i, { removed: e.target.value })} />
            <SelectField label="Happens in" value={r.month} options={MONTHS} onChange={(e) => patch("restructuring", i, { month: e.target.value })} />
            <TextField label="Severance (months of pay)" type="number" inputMode="numeric" min={0} max={12} value={r.severance} onChange={(e) => patch("restructuring", i, { severance: e.target.value })} />
          </RowFrame>
        ))}
      </Section>
      <Section title="Pay raise" hint="Raise pay for everyone, one department or one pay grade, from a month on." rows={value.compensation.length} addLabel="Add pay raise row"
        add={() => onChange({ ...value, compensation: [...value.compensation, { percent: "", scope: "all", value: "", month: "1" }] })}>
        {value.compensation.map((c, i) => (
          <RowFrame key={i} label={`Pay raise row ${i + 1}`} onRemove={() => drop("compensation", i)}>
            <TextField label="Raise (%)" type="number" inputMode="decimal" min={0} max={30} step="any" value={c.percent} onChange={(e) => patch("compensation", i, { percent: e.target.value })} />
            <SelectField label="Applies to" value={c.scope} options={[{ value: "all", label: "Everyone" }, { value: "department", label: "One department" }, { value: "pay_grade", label: "One pay grade" }]}
              onChange={(e) => patch("compensation", i, { scope: e.target.value as RaiseRow["scope"], value: "" })} />
            {c.scope === "department" && <SelectField label="Department" value={c.value} placeholder="Choose" options={deptOptions} onChange={(e) => patch("compensation", i, { value: e.target.value })} />}
            {c.scope === "pay_grade" && <TextField label="Pay grade" hint="The grade code, as written in Core HR." value={c.value} onChange={(e) => patch("compensation", i, { value: e.target.value })} />}
            <SelectField label="Starts in" value={c.month} options={MONTHS} onChange={(e) => patch("compensation", i, { month: e.target.value })} />
          </RowFrame>
        ))}
      </Section>
    </div>
  );
}
