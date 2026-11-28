import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useAuth } from "@/app/auth";
import { analyticsApi, type Scenario, type ScenarioResult } from "@/services/analytics/analytics";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { EMPTY_LEVERS, fromLevers, LeverForm, toLevers, validateLevers, type LeverState } from "./LeverForm";
import { ScenarioResultView } from "./ScenarioResultView";
import { Guard, message } from "./shared";

const back = (
  <Link to="/analytics/scenarios" className="inline-flex w-fit items-center gap-1.5 t-small text-accent hover:underline">
    <ArrowLeft aria-hidden className="size-4" /> All scenarios
  </Link>
);

function EditorBody({ scenario }: { scenario?: Scenario }) {
  const { can } = useAuth();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const [levers, setLevers] = useState<LeverState>(() => (scenario ? fromLevers(scenario.levers) : EMPTY_LEVERS));
  const [name, setName] = useState(scenario?.name ?? "");
  const [nameError, setNameError] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [result, setResult] = useState<ScenarioResult | null>(scenario?.result ?? null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const editable = scenario ? scenario.can_edit : true;
  const planner = can("analytics:plan");

  const simulate = useMutation({
    mutationFn: () => analyticsApi.simulate(toLevers(levers)),
    onSuccess: setResult,
  });
  const save = useMutation({
    mutationFn: () => (scenario ? analyticsApi.updateScenario(scenario.id, name.trim(), toLevers(levers)) : analyticsApi.saveScenario(name.trim(), toLevers(levers))),
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: ["analytics", "scenarios"] });
      qc.setQueryData(["analytics", "scenario", saved.id], saved);
      toast({ tone: "success", title: scenario ? "Scenario updated" : "Scenario saved", body: saved.name });
      if (scenario) setResult(saved.result);
      else navigate(`/analytics/scenarios/${saved.id}`, { replace: true });
    },
    onError: (e) => toast({ tone: "error", title: "Not saved", body: message(e, "The scenario was not saved.") }),
  });
  const remove = useMutation({
    mutationFn: () => analyticsApi.deleteScenario(scenario!.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["analytics", "scenarios"] });
      toast({ tone: "success", title: "Scenario deleted", body: scenario!.name });
      navigate("/analytics/scenarios", { replace: true });
    },
    onError: (e) => { setConfirmDelete(false); toast({ tone: "error", title: "Not deleted", body: message(e, "The scenario was not deleted.") }); },
  });

  const checked = () => {
    const found = validateLevers(levers);
    setProblems(found);
    return found.length === 0;
  };
  const run = () => { if (checked()) simulate.mutate(); };
  const saveNow = () => {
    if (name.trim().length < 2) { setNameError("Give the scenario a name."); return; }
    setNameError(null);
    if (checked()) save.mutate();
  };

  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader title={scenario ? scenario.name : "New scenario"}
        description={scenario ? `Saved ${scenario.as_of} by ${scenario.owner_name ?? "a former user"}. Saving again re-runs it on today's data.` : "Build a what-if from a hiring plan, a restructuring and a pay raise. Nothing is saved until you save it."} />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          {!editable && <p role="note" className="rounded-md bg-sunken px-4 py-3 t-small text-muted">Only the owner or an HR admin can change this scenario. You can still change the levers and run a simulation without saving.</p>}
          <Panel title="Levers">
            <LeverForm value={levers} onChange={(v) => { setLevers(v); setProblems([]); }} />
          </Panel>
          {problems.length > 0 && (
            <div role="alert" className="rounded-md border border-line bg-surface p-4 t-small text-danger">
              <p className="font-[600]">Fix these before running:</p>
              <ul className="mt-1 list-disc pl-5">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
            </div>
          )}
          <Button onClick={run} loading={simulate.isPending}>Run simulation</Button>
          {planner && editable ? (
            <Panel title={scenario ? "Save changes" : "Save scenario"}>
              <div className="flex flex-col gap-3">
                <TextField label="Scenario name" value={name} maxLength={120} onChange={(e) => { setName(e.target.value); setNameError(null); }} error={nameError ?? undefined} />
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" onClick={saveNow} loading={save.isPending}>{scenario ? "Save changes" : "Save scenario"}</Button>
                  {scenario && <Button variant="ghost" onClick={() => setConfirmDelete(true)}>Delete</Button>}
                </div>
              </div>
            </Panel>
          ) : (
            !planner && <p className="t-small text-muted">Saving a scenario needs the planning permission.</p>
          )}
        </div>
        <div className="min-w-0" aria-live="polite">
          {simulate.isPending && <Skeleton className="h-96 w-full" />}
          {simulate.isError && <ErrorState error={simulate.error} onRetry={() => simulate.mutate()} />}
          {!result && !simulate.isPending && !simulate.isError && <EmptyState title="Run the simulation">The effect on headcount, cost and capacity over 12 months appears here.</EmptyState>}
          {result && !simulate.isPending && <ScenarioResultView result={result} />}
        </div>
      </div>
      {scenario && (
        <ConfirmDialog open={confirmDelete} onOpenChange={setConfirmDelete} title="Delete this scenario?" destructive busy={remove.isPending}
          body={`"${scenario.name}" will be removed from the list and from any comparison.`} confirmLabel="Delete scenario" onConfirm={() => remove.mutate()} />
      )}
    </div>
  );
}

function Editor() {
  const { id } = useParams();
  const sid = id ? Number(id) : undefined;
  const q = useQuery({ queryKey: ["analytics", "scenario", sid], queryFn: () => analyticsApi.scenario(sid!), enabled: sid !== undefined && Number.isInteger(sid) });
  if (id === undefined) return <EditorBody />;
  if (q.isPending) return <div className="flex flex-col gap-4"><Skeleton className="h-8 w-64" /><Skeleton className="h-96 w-full" /></div>;
  if (q.isError) return <div className="flex flex-col gap-4">{back}<ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  return <EditorBody key={`${q.data.id}-${q.data.updated_at}`} scenario={q.data} />;
}

/** /analytics/scenarios/new and /analytics/scenarios/:id (MODULE3_PLAN.md 3.5). */
export function ScenarioEditorPage() {
  return (
    <Guard all={["analytics:read:all", "analytics:cost:read"]}>
      <Editor />
    </Guard>
  );
}
