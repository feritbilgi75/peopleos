import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { Plus } from "lucide-react";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Segmented } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { careerApi, type CareerPath, type CareerReadiness, type CareerStep, type CareerStepReadiness } from "@/services/talent/career";
import { PathEditor } from "./PathEditor";
import { CareerLinks, KEY, ReadinessMeter, errorText, missingText } from "./shared";

type View = "mine" | "manage";

function useTargetMutations() {
  const qc = useQueryClient();
  const toast = useToast();
  const refresh = () => void qc.invalidateQueries({ queryKey: KEY });
  const set = useMutation({
    mutationFn: (stepId: number) => careerApi.setTarget(stepId),
    onSuccess: (r) => {
      refresh();
      void qc.invalidateQueries({ queryKey: ["learning"] }); // the learning gaps follow the target
      toast({ tone: "success", title: "Target step saved", body: r.target ? `${r.target.path_name}: ${r.target.step_title}. Learning now shows what is still missing.` : undefined });
    },
    onError: (e) => toast({ tone: "error", title: "Could not save the target", body: errorText(e) }),
  });
  const clear = useMutation({
    mutationFn: () => careerApi.clearTarget(),
    onSuccess: () => {
      refresh();
      void qc.invalidateQueries({ queryKey: ["learning"] });
      toast({ tone: "success", title: "Target step cleared" });
    },
    onError: (e) => toast({ tone: "error", title: "Could not clear the target", body: errorText(e) }),
  });
  return { set, clear };
}

function TargetSection({ readiness, paths }: { readiness: CareerReadiness; paths: CareerPath[] }) {
  const { clear } = useTargetMutations();
  const target = readiness.steps.find((s) => s.is_target);
  const stepInfo = paths.flatMap((p) => p.steps.map((s) => ({ path: p, step: s }))).find((x) => x.step.id === readiness.target_step_id);
  if (!target || !stepInfo) {
    return (
      <EmptyState title="You have not chosen a target step yet">
        Pick a step in one of the paths below. Learning then shows the skills you still need for it.
      </EmptyState>
    );
  }
  return (
    <section aria-label="Your target step" className="enter rounded-md border border-line bg-surface p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="t-small text-muted">Your target step</p>
          <h2 className="t-heading">{target.title}</h2>
          <p className="t-small text-muted">{target.path_name}, step {target.position}</p>
        </div>
        <div className="flex gap-2">
          <Link to="/learning/me" className="inline-flex h-8 items-center rounded-md border border-line-strong bg-surface px-3 t-small font-[550] hover:bg-sunken">
            See courses for the gaps
          </Link>
          <Button size="sm" variant="ghost" loading={clear.isPending} onClick={() => clear.mutate()}>Clear target</Button>
        </div>
      </div>
      <div className="mt-4">
        <ReadinessMeter
          pct={target.readiness_pct}
          label={`Readiness for ${target.title}`}
          reason={`${target.skills_met} of ${target.skills_total} required skills met. ${missingText(target.missing)}`}
        />
      </div>
    </section>
  );
}

function StepRow({ step, ready, onTarget }: { step: CareerStep; ready: CareerStepReadiness | undefined; onTarget: (id: number) => void }) {
  const isTarget = ready?.is_target ?? false;
  return (
    <li className="grid gap-3 border-b border-line py-4 last:border-0 md:grid-cols-[minmax(0,1fr)_minmax(0,18rem)_auto] md:items-start">
      <div className="min-w-0">
        <p className="font-[550]"><span className="tabular text-subtle">{step.position}. </span>{step.title}</p>
        {step.summary && <p className="t-small text-muted measure">{step.summary}</p>}
        <p className="mt-1 t-small text-muted">
          {step.skills.length === 0 ? "No required skills listed." : step.skills.map((k) => `${k.skill_name} ${k.required_level}`).join(" · ")}
        </p>
      </div>
      {ready ? (
        <ReadinessMeter
          pct={ready.readiness_pct}
          label={`Readiness for ${step.title}`}
          reason={step.skills.length === 0 ? "No skills to compare." : `${ready.skills_met} of ${ready.skills_total} skills met`}
        />
      ) : (
        <span />
      )}
      <div className="md:text-right">
        {isTarget ? (
          <StatusPill tone="info">Your target</StatusPill>
        ) : (
          <Button size="sm" variant="secondary" aria-label={`Set as my target: ${step.title}`} onClick={() => onTarget(step.id)}>Set as my target</Button>
        )}
      </div>
    </li>
  );
}

function PathList({ paths, readiness }: { paths: CareerPath[]; readiness: CareerReadiness }) {
  const { set } = useTargetMutations();
  const byStep = new Map(readiness.steps.map((s) => [s.step_id, s]));
  return (
    <div className="flex flex-col gap-4">
      {paths.map((p) => (
        <section key={p.key} aria-label={p.name} className="enter rounded-md border border-line bg-surface px-5 pt-4">
          <h2 className="t-heading">{p.name}</h2>
          {p.description && <p className="t-small text-muted measure">{p.description}</p>}
          <ol className="mt-2">
            {p.steps.map((s) => (
              <StepRow key={s.id} step={s} ready={byStep.get(s.id)} onTarget={(id) => set.mutate(id)} />
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}

function MyPaths() {
  const paths = useQuery({ queryKey: [...KEY, "paths"], queryFn: careerApi.paths });
  const readiness = useQuery({ queryKey: [...KEY, "readiness"], queryFn: careerApi.readiness });
  if (paths.isError) return <ErrorState error={paths.error} onRetry={() => void paths.refetch()} />;
  if (readiness.isError) return <ErrorState error={readiness.error} onRetry={() => void readiness.refetch()} />;
  if (paths.isPending || readiness.isPending) return <Skeleton className="h-56 w-full" />;
  if (paths.data.length === 0) {
    return <EmptyState title="No career paths yet">HR defines career paths. When one exists you can pick a target step and see how ready you are.</EmptyState>;
  }
  return (
    <div className="flex flex-col gap-6">
      <TargetSection readiness={readiness.data} paths={paths.data} />
      <p className="t-small text-muted measure">
        Readiness is the share of a step's skills where your level reaches the level asked for, weighted by how much each skill matters. It uses your current levels, the ones your manager, a passed course or a certification set (see Learning). Your own rating is shown there beside them but does not count until it is confirmed.
      </p>
      <PathList paths={paths.data} readiness={readiness.data} />
    </div>
  );
}

function ManagePaths() {
  const paths = useQuery({ queryKey: [...KEY, "paths"], queryFn: careerApi.paths });
  const [editing, setEditing] = useState<CareerPath | "new" | null>(null);
  const columns: Column<CareerPath>[] = [
    {
      key: "name",
      header: "Path",
      cell: (p) => (
        <div className="min-w-0">
          <p className="font-[550]">{p.name}</p>
          <p className="t-small text-muted">{p.key}</p>
        </div>
      ),
    },
    { key: "steps", header: "Steps", hideOnMobile: true, cell: (p) => <span className="tabular">{p.steps.map((s) => s.title).join(" → ")}</span> },
    { key: "status", header: "Status", cell: (p) => <StatusPill tone={p.active ? "success" : "neutral"}>{p.active ? "Visible to employees" : "Hidden"}</StatusPill> },
    { key: "edit", header: "", className: "text-right", cell: (p) => <Button size="sm" variant="secondary" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}>Edit</Button> },
  ];
  return (
    <div className="enter flex flex-col gap-4">
      <div className="flex justify-end">
        <Button onClick={() => setEditing("new")}>
          <Plus aria-hidden className="size-4" />
          New path
        </Button>
      </div>
      {paths.isError ? (
        <ErrorState error={paths.error} onRetry={() => void paths.refetch()} />
      ) : (
        <DataTable caption="Career paths" columns={columns} rows={paths.data} rowKey={(p) => p.key} loading={paths.isPending} emptyText="No career paths yet. Create the first one." />
      )}
      {editing !== null && (
        <PathEditor key={editing === "new" ? "new" : editing.key} path={editing === "new" ? null : editing} open onOpenChange={(o) => !o && setEditing(null)} />
      )}
    </div>
  );
}

/** /careers: career paths, your target step and your readiness. HR also manages the paths here. */
export function CareersPage() {
  const { can } = useAuth();
  const hr = can("career:manage");
  const [view, setView] = useState<View>("mine");
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Careers" description="See the career paths, choose the step you aim for and check how ready you are." />
      <CareerLinks current="paths" can={can} />
      {hr && (
        <Segmented
          label="Career views"
          value={view}
          onChange={setView}
          options={[
            { value: "mine", label: "Paths and my target" },
            { value: "manage", label: "Manage paths" },
          ]}
        />
      )}
      {view === "mine" ? <MyPaths /> : <ManagePaths />}
    </div>
  );
}
