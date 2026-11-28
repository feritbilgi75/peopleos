import { useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { SelectField } from "@/components/ui/Fields";
import { Panel } from "@/components/ui/Page";
import { Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { recruitingApi, type Requisition, type RequisitionInput } from "@/services/talent/recruiting";
import { FormMessage, PersonPicker, errorField, errorText } from "./shared";

const MAX_SKILLS = 12;
const MAX_KEYWORDS = 20;
const FIVE = ["1", "2", "3", "4", "5"];
const LEVEL = FIVE.map((v) => ({ value: v, label: `Level ${v} of 5` }));
const WEIGHT = FIVE.map((v) => ({ value: v, label: `Weight ${v} of 5` }));

interface SkillRow { id: number; key: string; level: string; weight: string; required: boolean }
interface KeywordRow { id: number; term: string; weight: string }

let counter = 0;
const nextId = () => ++counter;
const newKey = () => globalThis.crypto?.randomUUID?.() ?? `req-${Date.now()}-${Math.random().toString(36).slice(2)}`;

/**
 * The requisition form, for a new draft or for editing a draft. A skill's weight decides how
 * much a match counts in the CV screening. "Required" only adds a note: it never rejects anyone.
 */
export function RequisitionForm({
  initial,
  onSaved,
  onCancel,
}: {
  initial?: Requisition;
  onSaved: (r: Requisition, submitted: boolean) => void;
  onCancel?: () => void;
}) {
  const { user } = useAuth();
  const idempotencyKey = useRef(newKey());
  const [title, setTitle] = useState(initial?.title ?? "");
  const [department, setDepartment] = useState(initial ? String(initial.department_id) : "");
  const [position, setPosition] = useState(initial?.position_id ? String(initial.position_id) : "");
  const [manager, setManager] = useState<number | null>(initial?.hiring_manager_employee_id ?? user?.employee_id ?? null);
  const [headcount, setHeadcount] = useState(String(initial?.headcount ?? 1));
  const [visibility, setVisibility] = useState(initial?.visibility ?? "external");
  const [skills, setSkills] = useState<SkillRow[]>(
    initial?.skills.map((s) => ({ id: nextId(), key: s.skill_key, level: String(s.min_level), weight: String(s.weight), required: s.required })) ?? [
      { id: nextId(), key: "", level: "3", weight: "3", required: false },
    ],
  );
  const [keywords, setKeywords] = useState<KeywordRow[]>(
    initial?.keywords.map((k) => ({ id: nextId(), term: k.term, weight: String(k.weight) })) ?? [],
  );
  const [localError, setLocalError] = useState<string | null>(null);

  const departments = useQuery({ queryKey: ["departments"], queryFn: api.departments });
  const skillOptions = useQuery({ queryKey: ["recruiting", "skills"], queryFn: recruitingApi.skills });
  const positions = useQuery({
    queryKey: ["recruiting", "positions", department],
    queryFn: () => recruitingApi.positions(Number(department)),
    enabled: department !== "",
  });

  const body = (): RequisitionInput => ({
    title: title.trim(),
    department_id: Number(department),
    position_id: position ? Number(position) : null,
    hiring_manager_employee_id: manager ?? 0,
    headcount: Number(headcount),
    visibility: visibility as RequisitionInput["visibility"],
    skills: skills.map((s) => ({ skill_key: s.key, min_level: Number(s.level), weight: Number(s.weight), required: s.required })),
    keywords: keywords.filter((k) => k.term.trim()).map((k) => ({ term: k.term.trim(), weight: Number(k.weight) })),
  });

  const save = useMutation({
    mutationFn: async (submit: boolean) => {
      let r = initial
        ? await recruitingApi.updateRequisition(initial.id, body())
        : await recruitingApi.createRequisition(body(), idempotencyKey.current);
      if (submit) r = await recruitingApi.submitRequisition(r.id);
      return { r, submit };
    },
    onSuccess: ({ r, submit }) => onSaved(r, submit),
  });

  const run = (submit: boolean) => {
    setLocalError(null);
    if (title.trim().length < 3) return setLocalError("Give the role a title of at least 3 characters.");
    if (!department) return setLocalError("Choose a department.");
    if (manager === null) return setLocalError("Choose the hiring manager.");
    if (skills.some((s) => !s.key)) return setLocalError("Choose a skill for every skill row, or remove the empty row.");
    save.mutate(submit);
  };
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    run(false);
  };

  const field = errorField(save.error);
  const err = (name: string) => (save.isError && field === name ? errorText(save.error) : undefined);
  const generic = save.isError && !["title", "department_id", "position_id", "hiring_manager_employee_id", "headcount", "visibility", "skills", "keywords"].includes(field ?? "");
  const usedKeys = new Set(skills.map((s) => s.key));

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-6" noValidate>
      <Panel title="The role" description="What you want to hire for, and who will lead the new person.">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Job title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} error={err("title")} className="sm:col-span-2" />
          <SelectField
            label="Department"
            value={department}
            onChange={(e) => { setDepartment(e.target.value); setPosition(""); }}
            placeholder={departments.isPending ? "Loading departments…" : "Choose a department"}
            options={(departments.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))}
            error={err("department_id")}
          />
          <SelectField
            label="Position (optional)"
            value={position}
            onChange={(e) => setPosition(e.target.value)}
            placeholder={department ? "No position" : "Choose a department first"}
            disabled={!department}
            options={(positions.data ?? []).map((p) => ({ value: String(p.id), label: `${p.title} (${p.code})` }))}
            error={err("position_id")}
          />
          <TextField label="Headcount" type="number" min={1} max={50} value={headcount} onChange={(e) => setHeadcount(e.target.value)} error={err("headcount")} hint="How many people to hire, 1 to 50." />
          <SelectField
            label="Who can see this opening"
            value={visibility}
            onChange={(e) => setVisibility(e.target.value as typeof visibility)}
            options={[
              { value: "external", label: "Outside candidates" },
              { value: "internal", label: "Employees only" },
              { value: "both", label: "Employees and outside candidates" },
            ]}
            error={err("visibility")}
          />
          <div className="sm:col-span-2">
            <PersonPicker
              label="Hiring manager"
              value={manager}
              onChange={(id) => setManager(id)}
              initialLabel={user ? `${user.display_name} (you)` : undefined}
              hint="A manager can name themselves or someone on their team. HR can name anyone."
              error={err("hiring_manager_employee_id")}
            />
          </div>
        </div>
      </Panel>

      <Panel title="Skills to look for" description={`Up to ${MAX_SKILLS}. The CV screening counts a skill by its weight, so give the important ones a higher weight.`}>
        {skillOptions.isPending && <Skeleton className="h-12 w-full" />}
        <ul className="flex flex-col gap-4" aria-label="Skills">
          {skills.map((s, i) => (
            <li key={s.id} className="enter grid gap-3 rounded-md border border-line p-3 sm:grid-cols-[minmax(0,2fr)_1fr_1fr_auto] sm:items-end">
              <SelectField
                label={`Skill ${i + 1}`}
                value={s.key}
                onChange={(e) => setSkills((xs) => xs.map((x) => (x.id === s.id ? { ...x, key: e.target.value } : x)))}
                placeholder="Choose a skill"
                options={(skillOptions.data ?? []).filter((o) => o.key === s.key || !usedKeys.has(o.key)).map((o) => ({ value: o.key, label: o.name }))}
              />
              <SelectField label="Level wanted" value={s.level} onChange={(e) => setSkills((xs) => xs.map((x) => (x.id === s.id ? { ...x, level: e.target.value } : x)))} options={LEVEL} />
              <SelectField label="Weight" value={s.weight} onChange={(e) => setSkills((xs) => xs.map((x) => (x.id === s.id ? { ...x, weight: e.target.value } : x)))} options={WEIGHT} />
              <div className="flex items-center justify-between gap-3 sm:justify-end">
                <label className="flex items-center gap-2 t-small">
                  <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={s.required} onChange={(e) => setSkills((xs) => xs.map((x) => (x.id === s.id ? { ...x, required: e.target.checked } : x)))} />
                  Required
                </label>
                <Button type="button" variant="ghost" size="sm" aria-label={`Remove skill ${i + 1}`} disabled={skills.length === 1} onClick={() => setSkills((xs) => xs.filter((x) => x.id !== s.id))}>
                  <X aria-hidden className="size-4" />
                </Button>
              </div>
            </li>
          ))}
        </ul>
        {err("skills") && <p role="alert" className="mt-2 t-small text-danger">{err("skills")}</p>}
        <Button type="button" variant="secondary" size="sm" className="mt-3" disabled={skills.length >= MAX_SKILLS} onClick={() => setSkills((xs) => [...xs, { id: nextId(), key: "", level: "3", weight: "3", required: false }])}>
          <Plus aria-hidden className="size-4" />
          Add a skill
        </Button>
      </Panel>

      <Panel title="Extra keywords" description={`Words that should appear in a good CV, up to ${MAX_KEYWORDS}. They count like skills.`}>
        {keywords.length === 0 && <p className="t-small text-muted">No extra keywords. Skills and their synonyms are enough for many roles.</p>}
        <ul className="flex flex-col gap-3" aria-label="Keywords">
          {keywords.map((k, i) => (
            <li key={k.id} className="enter grid gap-3 sm:grid-cols-[minmax(0,2fr)_1fr_auto] sm:items-end">
              <TextField label={`Keyword ${i + 1}`} value={k.term} maxLength={60} onChange={(e) => setKeywords((xs) => xs.map((x) => (x.id === k.id ? { ...x, term: e.target.value } : x)))} />
              <SelectField label="Weight" value={k.weight} onChange={(e) => setKeywords((xs) => xs.map((x) => (x.id === k.id ? { ...x, weight: e.target.value } : x)))} options={WEIGHT} />
              <Button type="button" variant="ghost" size="sm" aria-label={`Remove keyword ${i + 1}`} onClick={() => setKeywords((xs) => xs.filter((x) => x.id !== k.id))}>
                <X aria-hidden className="size-4" />
              </Button>
            </li>
          ))}
        </ul>
        {err("keywords") && <p role="alert" className="mt-2 t-small text-danger">{err("keywords")}</p>}
        <Button type="button" variant="secondary" size="sm" className="mt-3" disabled={keywords.length >= MAX_KEYWORDS} onClick={() => setKeywords((xs) => [...xs, { id: nextId(), term: "", weight: "2" }])}>
          <Plus aria-hidden className="size-4" />
          Add a keyword
        </Button>
      </Panel>

      {localError && <FormMessage>{localError}</FormMessage>}
      {generic && <FormMessage>{errorText(save.error)}</FormMessage>}
      <div className="flex flex-wrap justify-end gap-2">
        {onCancel && <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>}
        <Button type="submit" variant="secondary" loading={save.isPending && save.variables === false}>
          {initial ? "Save changes" : "Save draft"}
        </Button>
        <Button type="button" loading={save.isPending && save.variables === true} onClick={() => run(true)}>
          Save and send for approval
        </Button>
      </div>
    </form>
  );
}
