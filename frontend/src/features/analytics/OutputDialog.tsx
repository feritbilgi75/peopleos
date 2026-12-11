import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { analyticsApi, type OutputEntry } from "@/services/analytics/analytics";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog, Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { fmtAmount, monthLabel, recentMonths } from "./format";
import { message, stagger, useDepartments } from "./shared";

/** Zero or more, at most two decimals: what the API accepts (cents). */
const AMOUNT = /^\d+(\.\d{1,2})?$/;
const SHOWN = 12;
const per = (e: OutputEntry) => `${e.measure}: ${fmtAmount(e.value, e.unit)}`;

export interface KnownMeasure { measure: string; unit: string }

function Entries({ onProblem }: { onProblem: (text: string | null) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["analytics", "output", "entries"], queryFn: analyticsApi.outputEntries });
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [removing, setRemoving] = useState<OutputEntry | null>(null);
  const changed = () => {
    qc.invalidateQueries({ queryKey: ["analytics", "output"] });
    qc.invalidateQueries({ queryKey: ["analytics", "indicators"] });
    qc.invalidateQueries({ queryKey: ["analytics", "breakdown"] });
  };
  const correct = useMutation({
    mutationFn: (e: OutputEntry) => analyticsApi.correctOutputEntry(e.id, draft.trim()),
    onSuccess: (e) => { changed(); setEditing(null); onProblem(null); toast({ tone: "success", title: "Output corrected", body: per(e) }); },
    onError: (e) => onProblem(message(e, "The correction was not saved.")),
  });
  const remove = useMutation({
    mutationFn: (e: OutputEntry) => analyticsApi.deleteOutputEntry(e.id),
    onSuccess: () => { changed(); setRemoving(null); onProblem(null); toast({ tone: "success", title: "Output deleted" }); },
    onError: (e) => { setRemoving(null); onProblem(message(e, "The entry was not deleted.")); },
  });
  const submit = (e: OutputEntry) => {
    if (!AMOUNT.test(draft.trim())) return onProblem("The value must be zero or more, with at most two decimals.");
    onProblem(null);
    correct.mutate(e);
  };

  if (q.isPending) return <Skeleton className="h-24 w-full" />;
  if (q.isError) return <p role="alert" className="t-small text-danger">{message(q.error, "The entries could not be loaded.")}</p>;
  if (q.data.length === 0) return <p className="t-small text-muted">Nothing entered yet.</p>;
  return (
    <>
      <ul aria-label="Entered output" className="flex flex-col divide-y divide-line rounded-md border border-line">
        {q.data.slice(0, SHOWN).map((e, i) => (
          <li key={e.id} className="enter enter-stagger flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-3 py-2" style={stagger(i)}>
            <div className="min-w-0">
              <p className="t-body font-[560]">{monthLabel(e.month, true)}, {e.department_name ?? "whole company"}</p>
              {editing === e.id ? null : <p className="t-small text-muted tabular">{per(e)}</p>}
            </div>
            {editing === e.id ? (
              <div className="flex items-end gap-2">
                <TextField label={`New value for ${e.measure}`} inputMode="decimal" value={draft} className="w-36" onChange={(ev) => setDraft(ev.target.value)} />
                <Button size="sm" loading={correct.isPending} onClick={() => submit(e)}>Save</Button>
                <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
              </div>
            ) : (
              <div className="flex gap-1">
                <Button size="sm" variant="ghost" aria-label={`Correct ${e.measure} for ${monthLabel(e.month, true)}`} onClick={() => { setEditing(e.id); setDraft(String(e.value)); onProblem(null); }}>Correct</Button>
                <Button size="sm" variant="ghost" aria-label={`Delete ${e.measure} for ${monthLabel(e.month, true)}`} onClick={() => setRemoving(e)}>Delete</Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {q.data.length > SHOWN && <p className="t-small text-muted">The {SHOWN} latest of {q.data.length} entries are shown.</p>}
      <ConfirmDialog open={removing !== null} onOpenChange={(o) => !o && setRemoving(null)} destructive busy={remove.isPending}
        title="Delete this output entry?" confirmLabel="Delete entry" onConfirm={() => removing && remove.mutate(removing)}
        body={removing && `${monthLabel(removing.month, true)}, ${removing.department_name ?? "whole company"}, ${per(removing)}. The figure leaves the dashboard; the deletion is written to the audit log.`} />
    </>
  );
}

/**
 * The small "Enter output" form (HR): one figure for one month, one department (or the whole company)
 * and one measure, plus the figures entered so far to correct or delete. Past months are allowed.
 * Rows enter with the shared quiet entrance; the form has no motion of its own.
 */
export function OutputDialog({ known, defaultDepartment, onClose }: { known: KnownMeasure[]; defaultDepartment: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const depts = useDepartments();
  const months = recentMonths(25);
  const [month, setMonth] = useState(months[0]!);
  const [department, setDepartment] = useState(defaultDepartment);
  const [measure, setMeasure] = useState("");
  const [unit, setUnit] = useState("");
  const [value, setValue] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => analyticsApi.saveOutputEntry({ month, department_id: department ? Number(department) : null, measure: measure.trim(), unit: unit.trim(), value: value.trim() }),
    onSuccess: (e) => {
      qc.invalidateQueries({ queryKey: ["analytics", "output"] });
      qc.invalidateQueries({ queryKey: ["analytics", "indicators"] });
      qc.invalidateQueries({ queryKey: ["analytics", "breakdown"] });
      toast({ tone: "success", title: "Output entered", body: `${monthLabel(e.month, true)}, ${per(e)}.` });
      setValue("");
      setProblem(null);
    },
    onError: (e) => setProblem(message(e, "The output was not saved.")),
  });
  const submit = () => {
    if (!measure.trim()) return setProblem("Name the measure, for example Revenue or Tickets resolved.");
    if (!unit.trim()) return setProblem("Give the unit, for example TRY or tickets.");
    if (!AMOUNT.test(value.trim())) return setProblem("The value must be zero or more, with at most two decimals.");
    setProblem(null);
    save.mutate();
  };
  const pickMeasure = (text: string) => {
    setMeasure(text);
    const match = known.find((k) => k.measure.toLowerCase() === text.trim().toLowerCase());
    if (match) setUnit(match.unit);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side title="Enter output"
      description="Work output for a month, such as revenue or tickets resolved. The dashboard divides it by that month's FTE. Leave the department empty for a company-wide figure."
      footer={<><Button variant="secondary" onClick={onClose}>Close</Button><Button type="submit" form="output-form" loading={save.isPending}>Save output</Button></>}>
      <div className="flex flex-col gap-5">
        <form id="output-form" className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); submit(); }} aria-label="Enter output">
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField label="Month" value={month} onChange={(e) => setMonth(e.target.value)} options={months.map((m) => ({ value: m, label: monthLabel(m, true) }))} />
            <SelectField label="Department" value={department} placeholder="Whole company" onChange={(e) => setDepartment(e.target.value)}
              options={(depts.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))} />
          </div>
          <div className="grid gap-3 sm:grid-cols-[1fr_8rem]">
            <TextField label="Measure" list="output-measures" value={measure} maxLength={60} onChange={(e) => pickMeasure(e.target.value)} hint="A free name. The same name in every month makes one series." />
            <TextField label="Unit" value={unit} maxLength={24} onChange={(e) => setUnit(e.target.value)} />
          </div>
          <datalist id="output-measures">{known.map((k) => <option key={k.measure} value={k.measure} />)}</datalist>
          <TextField label="Value" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} hint="Zero or more, up to two decimals." />
          {problem && <p role="alert" className="t-small text-danger">{problem}</p>}
        </form>
        <div className="flex flex-col gap-2">
          <h3 className="t-body font-[600]">Entered so far</h3>
          <Entries onProblem={setProblem} />
        </div>
      </div>
    </Dialog>
  );
}
