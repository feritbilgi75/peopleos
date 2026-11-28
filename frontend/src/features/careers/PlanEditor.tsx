import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { useToast } from "@/components/ui/Toast";
import { careerApi, type CareerPlan, type Readiness } from "@/services/talent/career";
import { FormMessage, KEY, PersonPicker, READINESS_TEXT, errorText, readinessOptions } from "./shared";

const MAX_SUCCESSORS = 5;
const RISKS = [
  { value: "low", label: "Low risk of loss" },
  { value: "medium", label: "Medium risk of loss" },
  { value: "high", label: "High risk of loss" },
];

interface Row {
  employee_id: number;
  name: string;
  readiness: Readiness | ""; // "" lets the readiness score decide
  note: string;
  pct: number | null;
  suggested: Readiness | null;
}

const rowsOf = (plan: CareerPlan | null): Row[] =>
  (plan?.successors ?? []).map((s) => ({
    employee_id: s.employee_id,
    name: `${s.name}, ${s.job_title}`,
    readiness: s.readiness as Readiness,
    note: s.note,
    pct: s.readiness_pct ?? null,
    suggested: (s.suggested_readiness as Readiness | null) ?? null,
  }));

/**
 * One succession plan: who holds the post, the step successors are measured against, and up
 * to five ranked successors. The readiness score is advice; the level saved is HR's choice.
 */
export function PlanEditor({
  position,
  plan,
  onClose,
}: {
  position: { id: number; title: string };
  plan: CareerPlan | null;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [incumbent, setIncumbent] = useState<number | null>(plan?.incumbent_employee_id ?? null);
  const [incumbentName, setIncumbentName] = useState(plan?.incumbent_name ?? "");
  const [step, setStep] = useState(plan?.target_step_id ? String(plan.target_step_id) : "");
  const [risk, setRisk] = useState(plan?.risk_of_loss ?? "medium");
  const [rows, setRows] = useState<Row[]>(() => rowsOf(plan));
  const [adding, setAdding] = useState<number | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const paths = useQuery({ queryKey: [...KEY, "paths"], queryFn: careerApi.paths, staleTime: 60_000 });
  const stepOptions = (paths.data ?? []).flatMap((p) => p.steps.map((s) => ({ value: String(s.id), label: `${p.name}: ${s.title}` })));

  const add = (id: number | null, label?: string) => {
    if (id === null) return;
    if (rows.some((r) => r.employee_id === id)) return setMessage("This person is already on the list.");
    if (id === incumbent) return setMessage("The incumbent cannot be their own successor.");
    setMessage(null);
    setRows((xs) => [...xs, { employee_id: id, name: label ?? `Employee ${id}`, readiness: "", note: "", pct: null, suggested: null }]);
    setAdding(null);
  };
  const move = (i: number, d: -1 | 1) =>
    setRows((xs) => {
      const j = i + d;
      if (j < 0 || j >= xs.length) return xs;
      const next = [...xs];
      [next[i], next[j]] = [next[j]!, next[i]!];
      return next;
    });

  const save = useMutation({
    mutationFn: async () => {
      const fields = { incumbent_employee_id: incumbent, target_step_id: step ? Number(step) : null, risk_of_loss: risk as "low" | "medium" | "high" };
      const saved = plan ? await careerApi.updatePlan(plan.id, fields) : await careerApi.createPlan({ position_id: position.id, ...fields });
      return careerApi.setSuccessors(
        saved.id,
        rows.map((r) => ({ employee_id: r.employee_id, readiness: r.readiness || null, note: r.note.trim() })),
      );
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Succession plan saved", body: position.title });
      onClose();
    },
    onError: (e) => setMessage(errorText(e)),
  });

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      side
      title={`Succession plan: ${position.title}`}
      description="Only HR sees this. Employees and managers never do, and every read is audited."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={save.isPending} onClick={() => save.mutate()}>Save plan</Button>
        </>
      }
    >
      <div className="flex flex-col gap-5">
        <div className="flex flex-col gap-2">
          <p className="t-small font-[550]">Incumbent</p>
          <p className="t-body">{incumbent === null ? "No incumbent named" : incumbentName || `Employee ${incumbent}`}</p>
          <PersonPicker
            label="New incumbent"
            searchLabel="Search for the incumbent"
            value={incumbent}
            onChange={(id, label) => {
              setIncumbent(id);
              setIncumbentName(label ?? "");
            }}
          />
          {incumbent !== null && <div><Button size="sm" variant="ghost" onClick={() => setIncumbent(null)}>No incumbent</Button></div>}
        </div>
        <SelectField label="Step successors are measured against" value={step} placeholder="No step: readiness cannot be scored" options={stepOptions} onChange={(e) => setStep(e.target.value)} hint="With a step, each successor gets a readiness score from their skill levels." />
        <SelectField label="Risk of losing the incumbent" value={risk} options={RISKS} onChange={(e) => setRisk(e.target.value as typeof risk)} />
        <section aria-label="Successors" className="flex flex-col gap-3">
          <h3 className="t-body font-[600]">Successors, best first ({rows.length} of {MAX_SUCCESSORS})</h3>
          {rows.length === 0 && <p className="t-small text-muted">No successor named yet.</p>}
          <ol className="flex flex-col gap-3">
            {rows.map((r, i) => (
              <li key={r.employee_id} className="enter flex flex-col gap-2 rounded-md border border-line p-3">
                <div className="flex items-start justify-between gap-2">
                  <p className="t-body font-[550]"><span className="tabular text-subtle">{i + 1}. </span>{r.name}</p>
                  <div className="flex shrink-0 gap-1">
                    <Button type="button" size="sm" variant="ghost" aria-label={`Move ${r.name} up`} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp aria-hidden className="size-4" /></Button>
                    <Button type="button" size="sm" variant="ghost" aria-label={`Move ${r.name} down`} disabled={i === rows.length - 1} onClick={() => move(i, 1)}><ArrowDown aria-hidden className="size-4" /></Button>
                    <Button type="button" size="sm" variant="ghost" aria-label={`Remove ${r.name}`} onClick={() => setRows((xs) => xs.filter((x) => x.employee_id !== r.employee_id))}><Trash2 aria-hidden className="size-4" /></Button>
                  </div>
                </div>
                <SelectField
                  label={`Readiness of ${r.name}`}
                  value={r.readiness}
                  placeholder="Let the readiness score decide"
                  options={readinessOptions}
                  onChange={(e) => setRows((xs) => xs.map((x) => (x.employee_id === r.employee_id ? { ...x, readiness: e.target.value as Readiness | "" } : x)))}
                  hint={r.pct === null ? "No score yet: pick a step above and save to see one." : `Score ${Math.round(r.pct)}% for the step. It suggests: ${r.suggested ? READINESS_TEXT[r.suggested] : "no level"}.`}
                />
              </li>
            ))}
          </ol>
          {rows.length < MAX_SUCCESSORS ? (
            <div className="flex flex-col gap-2">
              <PersonPicker label="Add a successor" searchLabel="Search for a successor" value={adding} onChange={(id, label) => (id === null ? setAdding(null) : add(id, label))} />
            </div>
          ) : (
            <p className="t-small text-muted">A plan has at most {MAX_SUCCESSORS} successors.</p>
          )}
        </section>
        {message && <FormMessage>{message}</FormMessage>}
      </div>
    </Dialog>
  );
}
