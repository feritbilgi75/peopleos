import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { useToast } from "@/components/ui/Toast";
import {
  performanceApi,
  type Cycle,
  type EmployeeReview,
  type MyReview,
  type ReviewInput,
  type ReviewResult,
} from "@/services/talent/performance";
import { CalibrationForm, ReviewForm } from "./ReviewForm";
import { CYCLE_HINT, CYCLE_STATUS, ProgressBar, ReviewReadout, Status } from "./shared";

const linkClass = "text-accent hover:underline";

/** The cycle's name, phase and what the phase asks of people. */
function CycleLine({ cycle, withName }: { cycle: Cycle; withName?: boolean }) {
  return (
    <span className="flex flex-col items-start gap-2">
      <span className="flex flex-wrap items-center gap-2">
        {withName && cycle.name}
        <Status map={CYCLE_STATUS} value={cycle.status} />
      </span>
      <span>{CYCLE_HINT[cycle.status] ?? ""}</span>
    </span>
  );
}

/** Goal progress as a bar beside its number, with a link to the goals themselves. */
function GoalProgress({ pct, goalsHref }: { pct: number | null; goalsHref: string }) {
  return (
    <section className="enter flex flex-col gap-2 rounded-md border border-line bg-surface p-5" aria-label="Goal progress">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="t-body font-[560] tabular">{pct === null ? "No goal measures yet" : `Goal progress ${Math.round(pct)}%`}</p>
        <Link to={goalsHref} className={`t-small ${linkClass}`}>
          View goals
        </Link>
      </div>
      <ProgressBar pct={pct} label="Goal progress" />
    </section>
  );
}

/** The released rating, and whether HR changed it. */
function ResultBlock({ result, prefix }: { result: ReviewResult; prefix: string }) {
  return (
    <section className="enter flex flex-col gap-1.5 rounded-md border border-line bg-surface p-5" aria-label="Released rating">
      <p className="t-heading tabular">
        {prefix}: {result.overall} of 5, {result.label}
      </p>
      {result.calibrated && <p className="t-small text-muted">HR adjusted this rating after comparing teams.</p>}
    </section>
  );
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="enter flex flex-col gap-3" aria-label={title}>
      <div>
        <h2 className="t-heading">{title}</h2>
        {description && <p className="t-small text-muted">{description}</p>}
      </div>
      {children}
    </section>
  );
}

/** Not a card: a plain sentence in a quiet box for what is not there yet. */
function Pending({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="enter flex flex-col gap-1 rounded-md border border-dashed border-line-strong bg-surface p-5" aria-label={title}>
      <h3 className="t-heading">{title}</h3>
      <p className="t-body text-muted measure">{children}</p>
    </section>
  );
}

function MyReviewView({ cycleId }: { cycleId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = ["performance", "review", "self", cycleId];
  const q = useQuery({ queryKey: key, queryFn: () => performanceApi.myReview(cycleId) });
  const save = useMutation({
    mutationFn: (body: ReviewInput) => performanceApi.saveMyReview(cycleId, body),
    onSuccess: (data, body) => {
      qc.setQueryData(key, data);
      void qc.invalidateQueries({ queryKey: ["performance", "overview"] });
      toast({ tone: "success", title: body.submit ? "Review submitted" : "Draft saved" });
    },
  });
  const data = q.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={data ? data.cycle.name : "Review"} description={data ? <CycleLine cycle={data.cycle} /> : "Your review in one cycle."} />
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {data && <MyReviewBody data={data} cycleId={cycleId} save={save} />}
    </div>
  );
}

function MyReviewBody({
  data,
  cycleId,
  save,
}: {
  data: MyReview;
  cycleId: number;
  save: { mutate: (body: ReviewInput) => void; isPending: boolean; error: unknown };
}) {
  const { cycle, self_review: mine, manager_review: manager, result } = data;
  const submitted = mine?.status === "submitted";
  const released = result !== null;
  return (
    <>
      <GoalProgress pct={data.goal_progress_pct} goalsHref={`/performance?cycle=${cycleId}`} />
      {released && <ResultBlock result={result} prefix="Your rating" />}
      {released && manager && <ReviewReadout review={manager} competencies={data.competencies} scale={data.scale} title="Your manager's review" />}
      {released && !manager && <Pending title="Your manager's review">There is no manager review for this cycle.</Pending>}
      {!released && !submitted && cycle.status === "self_review" && data.can_edit ? (
        <Section title="Your self review" description="Rate each area, choose an overall rating and add comments. Save a draft any time.">
          <ReviewForm
            competencies={data.competencies}
            scale={data.scale}
            initial={mine}
            kind="self"
            onSave={save.mutate}
            busy={save.isPending}
            error={save.error}
          />
        </Section>
      ) : mine ? (
        <ReviewReadout review={mine} competencies={data.competencies} scale={data.scale} title="Your self review" />
      ) : released ? (
        <Pending title="Your self review">You did not submit a self review in this cycle.</Pending>
      ) : cycle.status === "draft" || cycle.status === "goal_setting" ? (
        <Pending title="Self reviews open later">HR opens self reviews after goal setting. Until then you can set goals and record check-ins.</Pending>
      ) : (
        <Pending title="Self reviews are closed">This cycle no longer takes self reviews.</Pending>
      )}
      {!released && (
        <Pending title="Your manager's review">
          {submitted
            ? "Waiting for your manager. Their review appears here after release."
            : "Your manager's review appears here after release."}
        </Pending>
      )}
    </>
  );
}

function EmployeeReviewView({ cycleId, employeeId }: { cycleId: number; employeeId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = ["performance", "review", "employee", cycleId, employeeId];
  const q = useQuery({ queryKey: key, queryFn: () => performanceApi.employeeReview(cycleId, employeeId) });
  const done = (data: EmployeeReview, title: string) => {
    qc.setQueryData(key, data);
    void qc.invalidateQueries({ queryKey: ["performance", "team"] });
    void qc.invalidateQueries({ queryKey: ["performance", "overview"] });
    toast({ tone: "success", title, body: data.employee_name });
  };
  const write = useMutation({
    mutationFn: (body: ReviewInput) => performanceApi.saveManagerReview(cycleId, employeeId, body),
    onSuccess: (data, body) => done(data, body.submit ? "Review submitted" : "Draft saved"),
  });
  const calibrate = useMutation({
    mutationFn: (v: { overall: number; note: string }) => performanceApi.calibrate(cycleId, employeeId, v.overall, v.note),
    onSuccess: (data) => done(data, "Calibration saved"),
  });
  const data = q.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={data ? data.employee_name : "Review"}
        description={
          data ? (
            <span className="flex flex-col items-start gap-2">
              <span>{data.job_title}</span>
              <CycleLine cycle={data.cycle} withName />
            </span>
          ) : (
            "A review in one cycle."
          )
        }
      />
      {q.isPending && <Skeleton className="h-48 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {data && (
        <>
          <GoalProgress pct={data.goal_progress_pct} goalsHref={`/performance?cycle=${cycleId}&employee=${employeeId}`} />
          {data.result && <ResultBlock result={data.result} prefix="Rating" />}
          {data.self_review ? (
            <ReviewReadout review={data.self_review} competencies={data.competencies} scale={data.scale} title="Self review" />
          ) : (
            <Pending title="Self review">Not submitted yet.</Pending>
          )}
          {data.can_write_manager_review ? (
            <Section title="Manager review" description="Rate each area, choose an overall rating and add comments. Save a draft any time.">
              <ReviewForm
                competencies={data.competencies}
                scale={data.scale}
                initial={data.manager_review}
                kind="manager"
                onSave={write.mutate}
                busy={write.isPending}
                error={write.error}
              />
            </Section>
          ) : data.manager_review ? (
            <div className="flex flex-col gap-3">
              <ReviewReadout review={data.manager_review} competencies={data.competencies} scale={data.scale} title="Manager review" />
              {data.manager_review.calibrated_overall !== null && (
                <p className="enter t-body">
                  Calibrated to <span className="font-[560] tabular">{data.manager_review.calibrated_overall}</span>
                  {data.manager_review.calibration_note ? `: ${data.manager_review.calibration_note}` : ""}
                </p>
              )}
            </div>
          ) : (
            <Pending title="Manager review">No manager review yet.</Pending>
          )}
          {data.can_calibrate && (
            <Section title="Calibration" description="Set the final rating for this person. The manager's review stays as written.">
              <CalibrationForm
                scale={data.scale}
                initialOverall={data.manager_review?.calibrated_overall ?? data.manager_review?.overall ?? null}
                onSave={(overall, note) => calibrate.mutate({ overall, note })}
                busy={calibrate.isPending}
                error={calibrate.error}
              />
            </Section>
          )}
        </>
      )}
    </div>
  );
}

/** /performance/reviews/:cycleId. Without ?employee it is your own review; with it, someone you manage. */
export function ReviewCyclePage() {
  const { cycleId } = useParams();
  const [params] = useSearchParams();
  const id = Number(cycleId);
  const employee = params.get("employee");
  const employeeId = employee === null ? null : Number(employee);
  const valid = Number.isInteger(id) && id > 0 && (employeeId === null || (Number.isInteger(employeeId) && employeeId > 0));
  if (!valid) {
    return (
      <div className="flex flex-col gap-6">
        <PageHeader title="Review" />
        <EmptyState title="This review link is not valid">Open your review from the performance page.</EmptyState>
      </div>
    );
  }
  return employeeId === null ? (
    <MyReviewView key={id} cycleId={id} />
  ) : (
    <EmployeeReviewView key={`${id}-${employeeId}`} cycleId={id} employeeId={employeeId} />
  );
}
