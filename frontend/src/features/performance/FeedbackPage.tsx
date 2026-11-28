import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { MessageSquarePlus } from "lucide-react";
import { useSearchParams } from "react-router";
import { useAuth } from "@/app/auth";
import { ApiError } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { SelectField, Segmented } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { performanceApi, type PendingRequest, type SentRequest, type Summary360 } from "@/services/talent/performance";
import { AnswerDialog, NotesSection, PersonPicker, RequestDialog } from "./FeedbackParts";
import { CycleSelect, formatDate, useCycles, useSelectedCycle } from "./shared";

type Section = "answer" | "requests" | "summary" | "notes";
const SECTIONS: Section[] = ["answer", "requests", "summary", "notes"];
const LABEL: Record<Section, string> = {
  answer: "To answer",
  requests: "Your requests",
  summary: "360 summary",
  notes: "Notes",
};

const pendingKey = ["performance", "feedback", "mine"] as const;

function AnswerSection() {
  const q = useQuery({ queryKey: pendingKey, queryFn: performanceApi.requestsToAnswer });
  const [answering, setAnswering] = useState<PendingRequest | null>(null);
  if (q.isPending) return <Skeleton className="h-32 w-full" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (q.data.length === 0) {
    return <EmptyState title="Nothing to answer">When a colleague asks you for 360 feedback, it appears here.</EmptyState>;
  }
  return (
    <>
      <ul aria-label="Feedback requests to answer" className="divide-y divide-line rounded-md border border-line bg-surface">
        {q.data.map((r) => (
          <li key={r.id} className="enter grid gap-x-4 gap-y-2 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
            <div className="min-w-0">
              <p className="t-body font-[560]">{r.subject_name}</p>
              <p className="t-small text-muted">
                {r.subject_job_title}. {r.cycle_name}.{" "}
                <span className="tabular">{r.due_on ? `Answer by ${formatDate(r.due_on)}` : "No due date"}</span>
              </p>
            </div>
            <Button variant="secondary" size="sm" aria-label={`Answer feedback about ${r.subject_name}`} onClick={() => setAnswering(r)}>
              Answer
            </Button>
          </li>
        ))}
      </ul>
      {answering && <AnswerDialog key={answering.id} request={answering} onClose={() => setAnswering(null)} />}
    </>
  );
}

/** Who was asked, never who answered. Counts stay hidden until enough people have answered. */
function SentItem({ r }: { r: SentRequest }) {
  return (
    <li className="enter flex flex-col gap-1 px-4 py-3">
      <p className="t-body font-[560]">
        {r.subject_name} <span className="font-normal text-muted">· {r.cycle_name}</span>
      </p>
      <p className="t-small text-muted">Asked: {r.provider_names.join(", ")}</p>
      <p className="t-small tabular">
        {r.answered === null ? `Results appear once at least ${r.minimum} people answer` : `${r.answered} answered`}
      </p>
    </li>
  );
}

function RequestsSection() {
  const q = useQuery({ queryKey: ["performance", "feedback", "sent"], queryFn: performanceApi.requestsSent });
  const [asking, setAsking] = useState(false);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="t-body text-muted measure">Ask three to eight people for feedback. Their answers are anonymous.</p>
        <Button onClick={() => setAsking(true)}>
          <MessageSquarePlus aria-hidden className="size-4" />
          Ask for 360 feedback
        </Button>
      </div>
      {q.isPending && <Skeleton className="h-32 w-full" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data?.length === 0 && <EmptyState title="No requests yet">When you ask for feedback, you see who you asked here.</EmptyState>}
      {q.data && q.data.length > 0 && (
        <ul aria-label="Feedback you asked for" className="divide-y divide-line rounded-md border border-line bg-surface">
          {q.data.map((r) => (
            <SentItem key={`${r.cycle_id}-${r.subject_employee_id}`} r={r} />
          ))}
        </ul>
      )}
      {asking && <RequestDialog onClose={() => setAsking(false)} />}
    </div>
  );
}

function SummaryResult({ data }: { data: Summary360 }) {
  if (data.suppressed) {
    return (
      <div className="enter flex flex-col gap-1 rounded-md border border-line bg-surface p-5">
        <p className="t-heading">{data.responses} of at least {data.minimum} answers so far</p>
        <p className="t-body text-muted measure">The summary stays hidden until enough people answer, so no single answer can be traced.</p>
      </div>
    );
  }
  return (
    <section aria-label={`360 summary for ${data.subject_name}`} className="enter flex flex-col gap-4 rounded-md border border-line bg-surface p-5">
      <header className="flex flex-col gap-0.5">
        <h3 className="t-heading">{data.subject_name}</h3>
        <p className="t-small text-muted tabular">{data.responses} answers</p>
      </header>
      {data.overall_average !== null && (
        <p className="t-body">
          Overall <span className="font-[560] tabular">{data.overall_average} of 5</span>
        </p>
      )}
      <dl className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
        {data.averages.map((a) => (
          <div key={a.key} className="flex items-baseline justify-between gap-3 border-b border-line py-1">
            <dt className="t-small text-muted">{a.label}</dt>
            <dd className="t-body tabular">{a.average} of 5</dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-col gap-2">
        <h4 className="t-body font-[560]">Comments</h4>
        {data.comments.length === 0 ? (
          <p className="t-small text-muted">No one wrote a comment.</p>
        ) : (
          <ul aria-label="Comments" className="flex flex-col gap-2">
            {data.comments.map((c, i) => (
              <li key={i} className="enter whitespace-pre-line rounded-md bg-sunken px-3 py-2 t-body measure">
                {c}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function SummarySection() {
  const { user, can } = useAuth();
  const cycles = useCycles();
  const [chosen, setChosen] = useState("");
  const [who, setWho] = useState<"me" | "other">("me");
  const [other, setOther] = useState<number | null>(null);
  const cycle = useSelectedCycle(cycles.data, chosen);
  const mayPick = can("performance:review:team") || can("performance:manage");
  const employeeId = who === "me" ? (user?.employee_id ?? null) : other;
  const q = useQuery({
    queryKey: ["performance", "feedback", "summary", cycle?.id, employeeId],
    queryFn: () => performanceApi.summary360((cycle as { id: number }).id, employeeId as number),
    enabled: !!cycle && employeeId !== null,
    retry: false,
  });
  if (cycles.isPending) return <Skeleton className="h-32 w-full" />;
  if (cycles.isError) return <ErrorState error={cycles.error} onRetry={() => void cycles.refetch()} />;
  if (cycles.data.length === 0) return <EmptyState title="No review cycles yet">A 360 summary needs a review cycle. HR opens them.</EmptyState>;
  const notYet = who === "me" && q.error instanceof ApiError && q.error.status === 403;
  // Nobody, HR included, sees a summary while answers can still arrive.
  const stillOpen = q.error instanceof ApiError && q.error.code === "summary_hidden_until_closed";
  return (
    <div className="flex flex-col gap-4">
      <div className="grid items-start gap-4 sm:grid-cols-[minmax(0,18rem)_minmax(0,18rem)]">
        <CycleSelect cycles={cycles.data} value={chosen} onChange={setChosen} className="max-w-none" />
        {mayPick && (
          <SelectField
            label="Whose summary"
            value={who}
            onChange={(e) => setWho(e.target.value as "me" | "other")}
            options={[
              { value: "me", label: "Mine" },
              { value: "other", label: "Someone else" },
            ]}
          />
        )}
      </div>
      {who === "other" && <PersonPicker label="Person" value={other} onChange={setOther} />}
      {employeeId === null && who === "other" && <p className="t-small text-muted">Choose a person to see their summary.</p>}
      {q.isFetching && !q.data && employeeId !== null && <Skeleton className="h-40 w-full" />}
      {notYet && (
        <div className="enter rounded-md border border-line bg-surface p-5">
          <p className="t-body">Your 360 summary appears after your results are released.</p>
        </div>
      )}
      {stillOpen && (
        <div className="enter flex flex-col gap-1 rounded-md border border-line bg-surface p-5">
          <p className="t-heading">Hidden until feedback closes</p>
          <p className="t-body text-muted measure">The summary opens when this cycle moves past its feedback phases, so no single answer can be traced.</p>
        </div>
      )}
      {q.isError && !notYet && !stillOpen && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && <SummaryResult data={q.data} />}
    </div>
  );
}

/** /performance/feedback: 360 requests, answers, summaries and continuous notes. */
export function FeedbackPage() {
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const section: Section = SECTIONS.find((s) => s === asked) ?? "answer";
  const pending = useQuery({ queryKey: pendingKey, queryFn: performanceApi.requestsToAnswer });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Feedback" description="Ask for 360 feedback, answer requests and share notes of thanks or advice." />
      <Segmented
        label="Feedback sections"
        value={section}
        onChange={(s) => setParams({ tab: s }, { replace: true })}
        options={SECTIONS.map((s) => ({ value: s, label: LABEL[s], count: s === "answer" ? pending.data?.length : undefined }))}
      />
      <div key={section} role="tabpanel" aria-label={LABEL[section]} className="enter flex flex-col gap-4">
        {section === "answer" && <AnswerSection />}
        {section === "requests" && <RequestsSection />}
        {section === "summary" && <SummarySection />}
        {section === "notes" && <NotesSection />}
      </div>
    </div>
  );
}
