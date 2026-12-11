import { useState } from "react";
import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useAuth } from "@/app/auth";
import { analyticsApi, type SkillGap, type SkillGaps, type SkillSupply } from "@/services/analytics/analytics";
import { BarChart, ChartFigure, StackedBar } from "@/components/charts";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import { fmtInt, HIDDEN_TEXT } from "./format";
import { DepartmentSelect, Guard, message, stagger, useDepartments } from "./shared";

const share = (n: number) => `${Number(n.toFixed(1))}%`;
const points = (n: number) => `${Number(Math.abs(n).toFixed(1))} ${Math.abs(n) === 1 ? "point" : "points"}`;
const gapKey = (department: number, skill: string) => `${department}:${skill}`;

function status(g: SkillGap): { label: string; tone: "danger" | "warning" | "success" | "neutral" } {
  if (g.suppressed || g.gap_pp === null) return { label: "Hidden", tone: "neutral" };
  if (g.critical) return { label: "Critical gap", tone: "danger" };
  if (g.gap_pp > 0) return { label: "Short of target", tone: "warning" };
  return { label: "Target met", tone: "success" };
}

/** Department by skill. Each cell is words first ("42% (target 60%)"); the tint only repeats the size of the gap. */
function SupplyGrid({ supply, gaps }: { supply: SkillSupply; gaps: SkillGaps | undefined }) {
  const byCell = new Map((gaps?.gaps ?? []).map((g) => [gapKey(g.department_id, g.skill_key), g]));
  return (
    <div tabIndex={0} role="region" aria-label="Skill supply by department" className="overflow-x-auto rounded-md border border-line">
      <table className="w-full border-collapse text-left">
        <caption className="sr-only">Share of people at level {supply.level} or higher, by department and skill, with the target where one is set</caption>
        <thead>
          <tr className="border-b border-line bg-sunken/60">
            <th scope="col" className="h-10 px-4 t-small font-[560] text-muted">Department</th>
            {supply.skills.map((s) => <th key={s.key} scope="col" className="px-4 t-small font-[560] text-muted">{s.name}</th>)}
          </tr>
        </thead>
        <tbody>
          {supply.groups.map((grp, i) => (
            <tr key={grp.label} className="enter enter-stagger border-b border-line last:border-0" style={stagger(i)}>
              <th scope="row" className="px-4 py-2 text-left font-normal">
                <p className="t-body font-[560]">{grp.label}</p>
                {!grp.suppressed && grp.headcount !== null && <p className="t-small text-muted tabular">{fmtInt(grp.headcount)} people</p>}
              </th>
              {grp.suppressed ? (
                <td colSpan={Math.max(supply.skills.length, 1)} className="px-4 t-small text-muted">{HIDDEN_TEXT}</td>
              ) : supply.skills.map((s) => {
                const cell = grp.cells.find((c) => c.skill_key === s.key);
                const g = grp.department_id === null ? undefined : byCell.get(gapKey(grp.department_id, s.key));
                const short = g && !g.suppressed && g.gap_pp !== null && g.gap_pp > 0;
                const tint = g?.critical ? "bg-danger-soft" : short ? "bg-warning-soft" : "";
                return (
                  <td key={s.key} className={`px-4 py-2 align-top ${tint}`}>
                    <p className="t-body tabular">{cell?.share === null || cell?.share === undefined ? HIDDEN_TEXT : `${share(cell.share)}${g ? ` (target ${share(g.target_share)})` : ""}`}</p>
                    {g && !g.suppressed && g.gap_pp !== null && <p className="t-small text-muted">{g.critical ? "Critical: under half the target" : short ? `${points(g.gap_pp)} short` : "Target met"}</p>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function GapList({ gaps }: { gaps: SkillGaps }) {
  const [all, setAll] = useState(false);
  const sorted = [...gaps.gaps].sort((a, b) => (b.people_short ?? -1) - (a.people_short ?? -1));
  const shownRows = all ? sorted : sorted.slice(0, 10);
  const chart = sorted.filter((g) => !g.suppressed && g.actual_share !== null).slice(0, 8);
  const top = chart[0];
  const summary = top && (top.people_short ?? 0) > 0
    ? `Biggest gap: ${top.department_name}, ${top.skill_name}, at ${share(top.actual_share!)} against a target of ${share(top.target_share)}. That is ${top.people_short} ${top.people_short === 1 ? "person" : "people"} short.`
    : "No skill is short of its target in the groups that can be shown.";
  return (
    <div className="flex flex-col gap-5">
      <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Biggest skill gaps">
        <ChartFigure caption="Biggest skill gaps" summary={summary}
          note="Each bar is the share of people at the target level or higher. The tick is the target HR set. Groups under five people are left out.">
          <BarChart title="Share of people at the target level, against the target" summary={summary} targetLabel="Target" categoryHeader="Department and skill" valueHeader="Share now"
            format={share} data={chart.map((g) => ({ id: gapKey(g.department_id, g.skill_key), label: `${g.department_name}: ${g.skill_name}`, value: g.actual_share, target: g.target_share, tone: g.critical ? "danger" as const : (g.gap_pp ?? 0) > 0 ? "warning" as const : "success" as const }))} />
        </ChartFigure>
      </section>
      <div tabIndex={0} role="region" aria-label="Skill gaps" className="overflow-x-auto rounded-md border border-line bg-surface">
        <table className="w-full border-collapse text-left">
          <caption className="sr-only">Skill gaps, largest number of people short first</caption>
          <thead>
            <tr className="border-b border-line bg-sunken/60">
              {["Department", "Skill", "Now", "Target", "People short", "Status"].map((h, i) => (
                <th key={h} scope="col" className={`h-10 px-4 t-small font-[560] text-muted ${i >= 2 && i <= 4 ? "text-right" : ""}`}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shownRows.map((g, i) => {
              const s = status(g);
              return (
                <tr key={gapKey(g.department_id, g.skill_key)} className="enter enter-stagger border-b border-line last:border-0" style={stagger(i)}>
                  <th scope="row" className="h-11 px-4 text-left t-body font-normal">{g.department_name}</th>
                  <td className="px-4 t-body">{g.skill_name} <span className="t-small text-muted">level {g.target_level}+</span></td>
                  <td className="px-4 text-right t-body tabular">{g.actual_share === null ? "" : share(g.actual_share)}</td>
                  <td className="px-4 text-right t-body tabular">{share(g.target_share)}</td>
                  <td className="px-4 text-right t-body tabular">{g.people_short === null ? "" : fmtInt(g.people_short)}</td>
                  <td className="px-4">{s.label === "Hidden" ? <span className="t-small text-muted">{HIDDEN_TEXT}</span> : <StatusPill tone={s.tone}>{s.label}</StatusPill>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {sorted.length > 10 && (
        <Button variant="secondary" size="sm" className="w-fit" aria-pressed={all} onClick={() => setAll((v) => !v)}>
          {all ? "Show the first 10" : `Show all ${sorted.length}`}
        </Button>
      )}
    </div>
  );
}

function RoleCoverage() {
  const q = useQuery({ queryKey: ["analytics", "skills", "coverage"], queryFn: analyticsApi.roleCoverage });
  const d = q.data;
  const summary = d
    ? (() => {
        const best = [...d.roles].filter((r) => !r.ready.suppressed && r.ready.count !== null).sort((a, b) => b.ready.count! - a.ready.count!)[0];
        return best ? `${best.title} has the most people ready: ${best.ready.count}. Roles with a count under ${d.min_group_size} are hidden.` : `Every count is hidden because fewer than ${d.min_group_size} people are behind it.`;
      })()
    : "Loading role coverage.";
  return (
    <section className="enter rounded-md border border-line bg-surface p-5" aria-label="Role coverage">
      <ChartFigure caption="How many people are ready for each role" loading={q.isPending} error={q.error} onRetry={() => q.refetch()} summary={summary}
        note={d && <>Ready means a match of {d.ready_from} or more. Ready with development means {d.development_from} to {d.ready_from - 1}. It is the same match score as on <Link to="/talent" className="text-accent underline underline-offset-2">Talent decisions</Link>. Counts under {d.min_group_size} are hidden.</>}>
        {d && (
          <StackedBar title="People ready for each role" summary={summary} categoryHeader="Role" hiddenText={HIDDEN_TEXT} normalize={false} format={fmtInt}
            segments={[{ id: "ready", label: "Ready" }, { id: "development", label: "Ready with development" }, { id: "rest", label: "Not yet" }]}
            rows={d.roles.map((r) => ({ id: r.role_key, label: r.title, values: r.ready.count === null || r.development.count === null || r.rest.count === null ? null : [r.ready.count, r.development.count, r.rest.count] }))} />
        )}
      </ChartFigure>
    </section>
  );
}

/** The way into /analytics/skills/employees/:id: search by name, open the roles that fit best. */
function FindPerson() {
  const [text, setText] = useState("");
  const term = text.trim();
  const q = useQuery({ queryKey: ["analytics", "skills", "find", term], queryFn: () => api.employees({ q: term, limit: 6, offset: 0 }), enabled: term.length >= 2 });
  return (
    <Panel title="Match one person to roles" description="The three roles that fit best, with the skills and courses behind each score.">
      <div className="flex flex-col gap-3">
        <TextField label="Search by name or job title" className="max-w-sm" value={text} onChange={(e) => setText(e.target.value)} />
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data && (
          <ul aria-label="People found" className="enter flex max-w-sm flex-col divide-y divide-line rounded-md border border-line bg-surface">
            {q.data.items.length === 0 && <li className="px-4 py-3 t-small text-muted">Nobody matches “{term}”.</li>}
            {q.data.items.map((e) => (
              <li key={e.id}>
                <Link to={`/analytics/skills/employees/${e.id}`} className="flex flex-col px-4 py-2 hover:bg-sunken">
                  <span className="t-body font-[560] text-accent">{e.first_name} {e.last_name}</span>
                  <span className="t-small text-muted">{e.job_title}, {e.department_name}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Panel>
  );
}

interface TargetRow { skill: string; level: string; share: string }

function TargetsDialog({ supply, gaps, defaultDepartment, onClose }: { supply: SkillSupply; gaps: SkillGaps | undefined; defaultDepartment: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const depts = useDepartments();
  const rowsFor = (dept: string): TargetRow[] =>
    (gaps?.gaps ?? []).filter((g) => String(g.department_id) === dept).map((g) => ({ skill: g.skill_key, level: String(g.target_level), share: String(g.target_share) }));
  const [dept, setDept] = useState(defaultDepartment);
  const [rows, setRows] = useState<TargetRow[]>(() => rowsFor(defaultDepartment));
  const [problem, setProblem] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => analyticsApi.saveSkillTargets({ department_id: Number(dept), targets: rows.map((r) => ({ skill_key: r.skill, target_level: Number(r.level), target_share: Number(r.share) })) }),
    onSuccess: (t) => {
      qc.invalidateQueries({ queryKey: ["analytics", "skills"] });
      toast({ tone: "success", title: "Targets saved", body: `${t.count} for ${t.department_name}.` });
      onClose();
    },
    onError: (e) => setProblem(message(e, "The targets were not saved.")),
  });
  const submit = () => {
    if (!dept) return setProblem("Choose a department.");
    const keys = rows.map((r) => r.skill);
    if (rows.some((r) => !r.skill)) return setProblem("Choose a skill for every row.");
    if (new Set(keys).size !== keys.length) return setProblem("Each skill can appear only once.");
    if (rows.some((r) => !Number.isInteger(Number(r.level)) || Number(r.level) < 1 || Number(r.level) > 5)) return setProblem("Level must be 1 to 5.");
    if (rows.some((r) => r.share.trim() === "" || Number.isNaN(Number(r.share)) || Number(r.share) < 0 || Number(r.share) > 100)) return setProblem("Share must be a number from 0 to 100.");
    setProblem(null);
    save.mutate();
  };
  const patch = (i: number, p: Partial<TargetRow>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...p } : r)));
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} side title="Edit skill targets"
      description="This replaces the whole list for the department. A skill you remove loses its target."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={submit}>Save targets</Button></>}>
      <div className="flex flex-col gap-4">
        <SelectField label="Department" value={dept} placeholder="Choose" options={(depts.data ?? []).map((d) => ({ value: String(d.id), label: d.name }))}
          onChange={(e) => { setDept(e.target.value); setRows(rowsFor(e.target.value)); setProblem(null); }} />
        {rows.map((r, i) => (
          <fieldset key={i} className="grid grid-cols-[1fr_72px_88px_auto] items-end gap-2">
            <legend className="sr-only">Target {i + 1}</legend>
            <SelectField label="Skill" value={r.skill} placeholder="Choose" options={supply.skills.map((s) => ({ value: s.key, label: s.name }))} onChange={(e) => patch(i, { skill: e.target.value })} />
            <SelectField label="Level" value={r.level} options={[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))} onChange={(e) => patch(i, { level: e.target.value })} />
            <TextField label="Share (%)" type="number" inputMode="decimal" min={0} max={100} step="any" value={r.share} onChange={(e) => patch(i, { share: e.target.value })} />
            <Button type="button" variant="ghost" size="sm" className="mb-1" aria-label={`Remove target ${i + 1}`} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}><Trash2 aria-hidden className="size-4" /></Button>
          </fieldset>
        ))}
        <Button type="button" variant="secondary" size="sm" className="w-fit" disabled={!dept || rows.length >= supply.skills.length} onClick={() => setRows((rs) => [...rs, { skill: "", level: "3", share: "" }])}>
          <Plus aria-hidden className="size-4" /> Add target
        </Button>
        {problem && <p role="alert" className="t-small text-danger">{problem}</p>}
      </div>
    </Dialog>
  );
}

function Skills() {
  const { can } = useAuth();
  const wide = can("analytics:read:all");
  const [department, setDepartment] = useState("");
  const [editing, setEditing] = useState(false);
  const dep = department ? Number(department) : undefined;
  const supply = useQuery({ queryKey: ["analytics", "skills", "supply", department], queryFn: () => analyticsApi.skillSupply({ department_id: dep }) });
  const gaps = useQuery({ queryKey: ["analytics", "skills", "gaps", department], queryFn: () => analyticsApi.skillGaps({ department_id: dep }) });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Skills intelligence"
        description="Which skills the company has, which it lacks and where, and how many people are ready for each role. Groups under five people are hidden."
        actions={can("analytics:plan") && supply.data && <Button variant="secondary" onClick={() => setEditing(true)}>Edit targets</Button>} />
      {wide && <DepartmentSelect value={department} onChange={setDepartment} allLabel="All departments" className="w-full sm:w-60" />}

      <Panel title="Who has each skill" description={supply.data ? `Share of people at level ${supply.data.level} or higher, with the HR target in brackets.` : "Share of people at the target level or higher."}>
        {supply.isPending && <div role="status"><span className="sr-only">Loading skill supply</span><Skeleton className="h-40 w-full" /></div>}
        {supply.isError && <ErrorState error={supply.error} onRetry={() => supply.refetch()} />}
        {supply.data && (supply.data.groups.length === 0 || supply.data.skills.length === 0
          ? <EmptyState title="No skill data for this view">There are no assessed skills for this scope yet.</EmptyState>
          : <SupplyGrid supply={supply.data} gaps={gaps.data} />)}
      </Panel>

      {gaps.isPending && <Skeleton className="h-64 w-full" />}
      {gaps.isError && <ErrorState error={gaps.error} onRetry={() => gaps.refetch()} />}
      {gaps.data && (gaps.data.gaps.length === 0
        ? <EmptyState title="No targets set yet">{can("analytics:plan") ? "Use Edit targets to say how many people should reach a level in each skill." : "HR has not set skill targets for this scope."}</EmptyState>
        : <GapList gaps={gaps.data} />)}

      {wide && <RoleCoverage />}
      {can("talent:recommend") && <FindPerson />}
      {editing && supply.data && <TargetsDialog supply={supply.data} gaps={gaps.data} defaultDepartment={department} onClose={() => setEditing(false)} />}
    </div>
  );
}

/** /analytics/skills (MODULE3_PLAN.md 3.4). */
export function SkillsIntelligencePage() {
  return (
    <Guard any={["analytics:read:team", "analytics:read:all"]}>
      <Skills />
    </Guard>
  );
}
