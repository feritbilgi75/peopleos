import { useState } from "react";
import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { analyticsApi, type AgeAudit, type FairnessDimension, type ModelRun } from "@/services/analytics/analytics";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { fmtOne, HIDDEN_TEXT } from "./format";
import { Guard, message, stagger, SyntheticNotice } from "./shared";

/** Mirrors the server's activation rule so the button says why it is off. The server still decides. */
const AUC_FLOOR = 0.6;

const STATUS: Record<string, { label: string; tone: Tone }> = {
  candidate: { label: "Candidate", tone: "info" },
  active: { label: "Active", tone: "success" },
  retired: { label: "Retired", tone: "neutral" },
};

const auc = (r: ModelRun) => (typeof r.metrics.auc === "number" ? r.metrics.auc : null);
const rate = (r: ModelRun, k: string) => (typeof r.metrics[k] === "number" ? `${fmtOne((r.metrics[k] as number) * 100)}%` : "");
const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

const points = (n: number) => `${fmtOne(n * 100)} points`;

function FairnessTable({ d, maxGap }: { d: FairnessDimension; maxGap: number }) {
  return (
    <div className="flex flex-col gap-2">
      <div className="overflow-x-auto rounded-md border border-line">
        <table className="w-full border-collapse text-left">
          <caption className="sr-only">Share flagged and leavers flagged, by {d.label.toLowerCase()}</caption>
          <thead>
            <tr className="border-b border-line bg-sunken/60">
              {[d.label, "People", "Share flagged", "Leavers flagged"].map((h, i) => (
                <th key={h} scope="col" className={`h-10 px-4 t-small font-[560] text-muted ${i > 0 ? "text-right" : ""}`}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {d.groups.map((g, i) => (
              <tr key={g.label} className="enter enter-stagger border-b border-line last:border-0" style={stagger(i)}>
                <th scope="row" className="h-10 px-4 t-body font-normal">{g.label}</th>
                {g.suppressed || g.n === null || g.selection_rate === null ? (
                  <td colSpan={3} className="px-4 t-small text-muted">{HIDDEN_TEXT}</td>
                ) : (
                  <>
                    <td className="px-4 text-right t-body tabular">{g.n}</td>
                    <td className="px-4 text-right t-body tabular">{fmtOne(g.selection_rate * 100)}%</td>
                    <td className="px-4 text-right t-body tabular">{g.recall === null ? <span className="t-small text-muted">Too few leavers</span> : `${fmtOne(g.recall * 100)}%`}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="flex flex-wrap items-center gap-2 t-small text-muted">
        {d.selection_gap === null ? "Fewer than two groups are shown, so there is no gap to compare." : (
          <>
            Highest minus lowest share flagged: {points(d.selection_gap)}.
            {d.recall_gap !== null && <> Highest minus lowest leavers flagged: {points(d.recall_gap)}.</>}
          </>
        )}
        {d.review_needed
          ? <StatusPill tone="warning">Review needed: gap over {points(maxGap)}</StatusPill>
          : d.selection_gap !== null && <StatusPill tone="neutral">Within {points(maxGap)}</StatusPill>}
      </p>
    </div>
  );
}

/**
 * The protected-group audit (FR-ATTR-009). Age is never a model input: the server reads the age band
 * only to measure whether the model treats age groups alike, and says so here. Read-only, HR admin only.
 */
function AgeAuditSection({ audit, maxGap }: { audit: AgeAudit; maxGap: number }) {
  const left = audit.dimensions.reduce((n, d) => n + d.left_out_people, 0);
  return (
    <section aria-labelledby="age-audit-title" className="enter flex flex-col gap-3 border-t border-line pt-5">
      <h3 id="age-audit-title" className="t-heading">Audit by age band</h3>
      <p className="t-small text-muted measure">{audit.notice}</p>
      {audit.review_needed && (
        <p role="status" className="t-body measure">
          <StatusPill tone="warning" className="mr-2">Review needed</StatusPill>
          The age bands differ by more than {points(maxGap)}. This is a prompt for a person to look closer, and it changes nothing by itself.
        </p>
      )}
      {audit.dimensions.map((d) => <FairnessTable key={d.key} d={d} maxGap={maxGap} />)}
      {left > 0 && <p className="t-small text-muted measure">{left} {left === 1 ? "person has" : "people have"} no usable birth date and {left === 1 ? "is" : "are"} left out of this audit.</p>}
      {audit.unavailable.map((line) => <p key={line} className="t-small text-muted measure">{line}</p>)}
    </section>
  );
}

/** Read-only group check of one model (FR-ANALYTICS-303). It warns a human. It never acts. */
function FairnessBlock({ run }: { run: ModelRun }) {
  const q = useQuery({ queryKey: ["analytics", "attrition", "models", run.id, "fairness"], queryFn: () => analyticsApi.modelDetail(run.id) });
  const f = q.data?.fairness;
  return (
    <Panel className="enter" title={`Group check for model ${run.id}`}
      description="How the model's flags fall across departments, time in the company and, as a separate audit, age band, on rows it had not seen.">
      <div className="flex flex-col gap-4">
        {q.isPending && <Skeleton className="h-32 w-full" />}
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data && !f && <p className="t-body text-muted">There are no test rows to compare yet.</p>}
        {f && (
          <>
            <p className="t-small text-muted measure">{f.notice}</p>
            {f.review_needed && (
              <p role="status" className="t-body measure">
                <StatusPill tone="warning" className="mr-2">Review needed</StatusPill>
                At least one gap is larger than {points(f.max_gap)}. Look at the groups below with care. This is a prompt for a person to review, and it changes nothing by itself.
              </p>
            )}
            {f.dimensions.map((d) => <FairnessTable key={d.key} d={d} maxGap={f.max_gap} />)}
            <AgeAuditSection audit={f.age_audit} maxGap={f.max_gap} />
          </>
        )}
      </div>
    </Panel>
  );
}

function Models() {
  const qc = useQueryClient();
  const toast = useToast();
  const [activating, setActivating] = useState<ModelRun | null>(null);
  const q = useQuery({ queryKey: ["analytics", "attrition", "models"], queryFn: analyticsApi.models });
  // The group check is for the active model, or else the newest one.
  const checked = q.data?.find((r) => r.status === "active") ?? q.data?.[0];
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["analytics", "attrition"] });
  };
  const train = useMutation({
    mutationFn: analyticsApi.trainModel,
    onSuccess: (run) => { refresh(); toast({ tone: "success", title: "Model trained", body: `Model ${run.id} is a candidate. Check its test AUC before activating it.` }); },
    onError: (e) => toast({ tone: "error", title: "Not trained", body: message(e, "Training failed.") }),
  });
  const activate = useMutation({
    mutationFn: (id: number) => analyticsApi.activateModel(id),
    onSuccess: (a) => { setActivating(null); refresh(); toast({ tone: "success", title: "Model activated", body: `${a.scored} people were scored. The previous model is retired.` }); },
    onError: (e) => { setActivating(null); toast({ tone: "error", title: "Not activated", body: message(e, "Activation failed.") }); },
  });
  const deactivate = useMutation({
    mutationFn: (id: number) => analyticsApi.deactivateModel(id),
    onSuccess: () => { refresh(); toast({ tone: "success", title: "Model deactivated", body: "There are no scores until a model is activated." }); },
    onError: (e) => toast({ tone: "error", title: "Not deactivated", body: message(e, "Deactivation failed.") }),
  });

  return (
    <div className="flex flex-col gap-6">
      <Link to="/analytics/attrition" className="inline-flex w-fit items-center gap-1.5 t-small text-accent hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Attrition risk
      </Link>
      <PageHeader title="Attrition models"
        description="Train a model on past leavers, check how well it did on rows it had not seen, then activate it. One model is active at a time."
        actions={<Button onClick={() => train.mutate()} loading={train.isPending}>Train a new model</Button>} />
      <SyntheticNotice text={q.data?.[0]?.notice} />
      <p className="t-small text-muted" role="status" aria-live="polite">{train.isPending ? "Training. This can take up to 20 seconds." : ""}</p>
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data?.length === 0 && <EmptyState title="No models yet">Press Train a new model. It needs enough past leavers to learn from.</EmptyState>}
      {q.data && q.data.length > 0 && (
        // `relative` keeps the visually hidden "Action" header inside the scrolling box, not past the edge of the page.
        <div className="relative overflow-x-auto rounded-md border border-line bg-surface">
          <table className="w-full border-collapse text-left">
            <caption className="sr-only">Trained attrition models</caption>
            <thead>
              <tr className="border-b border-line bg-sunken/60">
                {["Model", "Status", "Trained", "Test AUC", "Recall", "Precision", "Rows (train, test)", ""].map((h, i) => (
                  <th key={`${h}${i}`} scope="col" className={`h-10 px-4 t-small font-[560] text-muted ${i >= 3 && i <= 6 ? "text-right" : ""}`}>{h || <span className="sr-only">Action</span>}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {q.data.map((r, i) => {
                const a = auc(r);
                const low = a === null || a < AUC_FLOOR;
                const s = STATUS[r.status] ?? { label: r.status, tone: "neutral" as Tone };
                return (
                  <tr key={r.id} className="enter enter-stagger border-b border-line align-top last:border-0" style={stagger(i)}>
                    <th scope="row" className="px-4 py-3 text-left font-normal">
                      <p className="t-body font-[560]">Model {r.id}</p>
                      <StatusPill tone="warning" className="mt-1">Synthetic data</StatusPill>
                    </th>
                    <td className="px-4 py-3"><StatusPill tone={s.tone}>{s.label}</StatusPill></td>
                    <td className="px-4 py-3 t-body">{when(r.trained_at)}</td>
                    <td className="px-4 py-3 text-right t-body tabular">
                      {a === null ? "n/a" : a.toFixed(2)}
                      {r.status === "candidate" && low && <p className="t-small text-danger">{a === null ? "No AUC, so it cannot be activated." : `Below ${AUC_FLOOR.toFixed(2)}, so it cannot be activated.`}</p>}
                    </td>
                    <td className="px-4 py-3 text-right t-body tabular">{rate(r, "recall")}</td>
                    <td className="px-4 py-3 text-right t-body tabular">{rate(r, "precision")}</td>
                    <td className="px-4 py-3 text-right t-body tabular">{r.n_train}, {r.n_test}</td>
                    <td className="px-4 py-3">
                      {r.status === "candidate" && <Button size="sm" disabled={low} onClick={() => setActivating(r)} aria-label={`Activate model ${r.id}`}>Activate</Button>}
                      {r.status === "active" && <Button size="sm" variant="secondary" loading={deactivate.isPending && deactivate.variables === r.id} onClick={() => deactivate.mutate(r.id)} aria-label={`Deactivate model ${r.id}`}>Deactivate</Button>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {checked && <FairnessBlock key={checked.id} run={checked} />}
      <ConfirmDialog open={!!activating} onOpenChange={(o) => !o && setActivating(null)} title={`Activate model ${activating?.id ?? ""}?`} confirmLabel="Activate" busy={activate.isPending}
        body="Every current employee is scored with this model and the active one is retired. Scores are decision support only; an HR admin reviews each one and records a note."
        onConfirm={() => activating && activate.mutate(activating.id)} />
    </div>
  );
}

/** /analytics/attrition/models (MODULE3_PLAN.md 3.3). */
export function AttritionModelsPage() {
  return (
    <Guard all={["attrition:model:manage"]}>
      <Models />
    </Guard>
  );
}
