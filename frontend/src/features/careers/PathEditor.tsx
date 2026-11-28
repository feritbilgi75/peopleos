import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { careerApi, type CareerPath } from "@/services/talent/career";
import { learningApi } from "@/services/talent/learning";
import { FormMessage, KEY, errorText, levelOptions, weightOptions } from "./shared";

interface SkillRow {
  skill_key: string;
  required_level: number;
  weight: number;
}
interface StepRow {
  id?: number;
  title: string;
  summary: string;
  skills: SkillRow[];
}

const MAX_STEPS = 10;
const MAX_SKILLS = 12;

const rowsOf = (path: CareerPath | null): StepRow[] =>
  path
    ? path.steps.map((s) => ({
        id: s.id,
        title: s.title,
        summary: s.summary,
        skills: s.skills.map((k) => ({ skill_key: k.skill_key, required_level: k.required_level, weight: k.weight })),
      }))
    : [{ title: "", summary: "", skills: [] }];

/** The first problem a person can fix before sending, or null. The server checks again. */
function problem(name: string, key: string, creating: boolean, steps: StepRow[]): string | null {
  if (creating && !/^[a-z0-9][a-z0-9_-]{1,39}$/.test(key)) return "The key uses 2 to 40 lowercase letters, digits, hyphens or underscores.";
  if (name.trim().length < 2) return "Give the path a name.";
  if (steps.length === 0) return "A path needs at least one step.";
  for (const [i, s] of steps.entries()) {
    if (s.title.trim().length < 2) return `Step ${i + 1} needs a title.`;
    const keys = s.skills.map((k) => k.skill_key);
    if (keys.some((k) => !k)) return `Step ${i + 1} has a skill row without a skill.`;
    if (new Set(keys).size !== keys.length) return `Step ${i + 1} lists a skill twice.`;
  }
  return null;
}

/** Create or edit a career path. HR only (the server checks `career:manage`). */
export function PathEditor({ path, open, onOpenChange }: { path: CareerPath | null; open: boolean; onOpenChange: (o: boolean) => void }) {
  const creating = path === null;
  const qc = useQueryClient();
  const toast = useToast();
  const [key, setKey] = useState("");
  const [name, setName] = useState(path?.name ?? "");
  const [description, setDescription] = useState(path?.description ?? "");
  const [active, setActive] = useState(path?.active ?? true);
  const [steps, setSteps] = useState<StepRow[]>(() => rowsOf(path));
  const [message, setMessage] = useState<string | null>(null);
  const skills = useQuery({ queryKey: ["learning", "skills"], queryFn: learningApi.skills, staleTime: 5 * 60_000 });
  const skillOptions = (skills.data ?? []).map((s) => ({ value: s.key, label: s.name }));

  const patch = (i: number, p: Partial<StepRow>) => setSteps((xs) => xs.map((s, n) => (n === i ? { ...s, ...p } : s)));
  const move = (i: number, d: -1 | 1) =>
    setSteps((xs) => {
      const j = i + d;
      if (j < 0 || j >= xs.length) return xs;
      const next = [...xs];
      [next[i], next[j]] = [next[j]!, next[i]!];
      return next;
    });
  const patchSkill = (i: number, k: number, p: Partial<SkillRow>) =>
    patch(i, { skills: steps[i]!.skills.map((s, n) => (n === k ? { ...s, ...p } : s)) });

  const save = useMutation({
    mutationFn: () => {
      const body = {
        name: name.trim(),
        description: description.trim(),
        active,
        steps: steps.map((s) => ({ id: s.id ?? null, title: s.title.trim(), summary: s.summary.trim(), skills: s.skills })),
      };
      return creating ? careerApi.createPath({ ...body, key: key.trim() }) : careerApi.updatePath(path.key, body);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      void qc.invalidateQueries({ queryKey: ["learning"] });
      toast({ tone: "success", title: creating ? "Path created" : "Path saved" });
      onOpenChange(false);
    },
    onError: (e) => setMessage(errorText(e)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const p = problem(name, key, creating, steps);
    setMessage(p);
    if (!p) save.mutate();
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      side
      title={creating ? "New career path" : `Edit ${path.name}`}
      description="Steps run in the order listed. Each step lists the skills and levels it asks for."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="path-form" loading={save.isPending}>{creating ? "Create path" : "Save path"}</Button>
        </>
      }
    >
      <form id="path-form" onSubmit={submit} className="flex flex-col gap-5" noValidate>
        {creating && <TextField label="Key" value={key} onChange={(e) => setKey(e.target.value)} hint="Short and fixed, for example eng-track." autoComplete="off" />}
        <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoComplete="off" />
        <TextField label="Description" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={1000} autoComplete="off" />
        <label className="flex items-center gap-2 t-body">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} className="size-4" />
          Employees can see this path
        </label>
        <ol className="flex flex-col gap-4">
          {steps.map((s, i) => (
            <li key={s.id ?? `new-${i}`} className="enter flex flex-col gap-3 rounded-md border border-line p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="t-body font-[600]">Step {i + 1}</h3>
                <div className="flex gap-1">
                  <Button type="button" size="sm" variant="ghost" aria-label={`Move step ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)}>
                    <ArrowUp aria-hidden className="size-4" />
                  </Button>
                  <Button type="button" size="sm" variant="ghost" aria-label={`Move step ${i + 1} down`} disabled={i === steps.length - 1} onClick={() => move(i, 1)}>
                    <ArrowDown aria-hidden className="size-4" />
                  </Button>
                  <Button type="button" size="sm" variant="ghost" aria-label={`Remove step ${i + 1}`} onClick={() => setSteps((xs) => xs.filter((_, n) => n !== i))}>
                    <Trash2 aria-hidden className="size-4" />
                  </Button>
                </div>
              </div>
              <TextField label={`Step ${i + 1} title`} value={s.title} onChange={(e) => patch(i, { title: e.target.value })} maxLength={120} autoComplete="off" />
              <TextField label={`Step ${i + 1} summary`} value={s.summary} onChange={(e) => patch(i, { summary: e.target.value })} maxLength={500} autoComplete="off" />
              <ul className="flex flex-col gap-3">
                {s.skills.map((k, n) => (
                  <li key={n} className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2 sm:grid-cols-[minmax(0,1fr)_9rem_8rem_auto]">
                    <SelectField label={`Step ${i + 1} skill ${n + 1}`} value={k.skill_key} placeholder="Choose a skill" options={skillOptions} onChange={(e) => patchSkill(i, n, { skill_key: e.target.value })} className="col-span-2 sm:col-span-1" />
                    <SelectField label="Level needed" value={String(k.required_level)} options={levelOptions} onChange={(e) => patchSkill(i, n, { required_level: Number(e.target.value) })} />
                    <SelectField label="Weight" value={String(k.weight)} options={weightOptions} onChange={(e) => patchSkill(i, n, { weight: Number(e.target.value) })} />
                    <Button type="button" size="sm" variant="ghost" aria-label={`Remove skill ${n + 1} from step ${i + 1}`} onClick={() => patch(i, { skills: s.skills.filter((_, m) => m !== n) })}>
                      <Trash2 aria-hidden className="size-4" />
                    </Button>
                  </li>
                ))}
              </ul>
              <div>
                <Button type="button" size="sm" variant="secondary" disabled={s.skills.length >= MAX_SKILLS} onClick={() => patch(i, { skills: [...s.skills, { skill_key: "", required_level: 3, weight: 2 }] })}>
                  <Plus aria-hidden className="size-4" />
                  Add a skill
                </Button>
                {s.skills.length >= MAX_SKILLS && <span className="ml-3 t-small text-muted">A step has at most {MAX_SKILLS} skills.</span>}
              </div>
            </li>
          ))}
        </ol>
        <div>
          <Button type="button" variant="secondary" disabled={steps.length >= MAX_STEPS} onClick={() => setSteps((xs) => [...xs, { title: "", summary: "", skills: [] }])}>
            <Plus aria-hidden className="size-4" />
            Add a step
          </Button>
        </div>
        {message && <FormMessage>{message}</FormMessage>}
      </form>
    </Dialog>
  );
}
