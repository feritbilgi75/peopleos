import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowUp, History, MessageSquarePlus, ShieldCheck } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api, ApiError, type CopilotMessage } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { cn } from "@/lib/cn";
import { relative } from "@/features/requests/labels";

const SUGGESTIONS = [
  "How many annual leave days do I have left?",
  "When is my next salary paid?",
  "Can I carry over unused holidays?",
  "Do I need a medical certificate when I am sick?",
  "Can I work from another country for a month?",
  "What is the status of my requests?",
  "Which benefits do I have?",
  "Yıllık izin hakkım kaç gün kaldı?",
  "Yan haklarım neler?",
];

const PROVIDER_LABEL: Record<string, string> = {
  deterministic: "Rule-based composer, no language model",
  openai_compatible: "Language model, limited to your record and the handbook",
  policy_guard: "Stopped by the privacy rule",
};

/** Renders the answer text: "- " lines become a list, [n] markers link to the source. */
function AnswerText({ text, onCite }: { text: string; onCite: (ref: number) => string | undefined }) {
  const inline = (s: string, k: number): ReactNode[] =>
    s.split(/(\[\d{1,2}\])/g).map((part, j) => {
      const m = part.match(/^\[(\d{1,2})\]$/);
      if (!m) return <span key={`${k}-${j}`}>{part}</span>;
      const href = onCite(Number(m[1]));
      return href ? (
        <Link key={`${k}-${j}`} to={href} className="ml-0.5 inline-grid h-4 min-w-4 place-items-center rounded-sm bg-accent-soft px-1 align-[2px] t-micro text-accent-hover hover:bg-accent hover:text-white" aria-label={`Source ${m[1]}`}>
          {m[1]}
        </Link>
      ) : null;
    });
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = (k: number) => {
    if (list.length) blocks.push(<ul key={`l${k}`} className="flex flex-col gap-1 pl-4 [&>li]:list-disc">{list.map((l, i) => <li key={i}>{inline(l, k * 100 + i)}</li>)}</ul>);
    list = [];
  };
  text.split("\n").forEach((line, k) => {
    if (line.startsWith("- ")) list.push(line.slice(2));
    else {
      flush(k);
      if (line.trim()) blocks.push(<p key={k}>{inline(line, k)}</p>);
    }
  });
  flush(9999);
  return <div className="flex flex-col gap-2 t-body">{blocks}</div>;
}

function Message({ m }: { m: CopilotMessage }) {
  if (m.role === "user")
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-lg rounded-br-sm bg-rail px-4 py-2.5 t-body text-rail-strong">{m.content}</p>
      </div>
    );
  const href = (ref: number) => {
    const c = m.citations.find((x) => x.ref === ref);
    return c ? `/policies/${c.document_key}?version=${c.version}` : undefined;
  };
  return (
    <article className="max-w-[92%] rounded-lg rounded-bl-sm border border-line bg-surface px-4 py-3" aria-label="Answer">
      {m.refused && (
        <p className="mb-2 flex items-center gap-1.5 t-small font-[560] text-neutral">
          <ShieldCheck aria-hidden className="size-4" /> Only your own data can be shared
        </p>
      )}
      <AnswerText text={m.content} onCite={href} />
      {m.citations.length > 0 && (
        <div className="mt-3 border-t border-line pt-2.5">
          <p className="t-small font-[560] text-muted">Sources</p>
          <ol className="mt-1 flex flex-col gap-0.5">
            {m.citations.map((c) => (
              <li key={c.ref} className="t-small">
                <span className="tabular text-subtle">{c.ref}.</span>{" "}
                <Link to={href(c.ref)!} className="text-accent hover:underline">{c.document_title}</Link>
                <span className="text-muted">, {c.heading} (version {c.version})</span>
              </li>
            ))}
          </ol>
        </div>
      )}
      <p className="mt-2 flex flex-wrap items-center gap-2 t-micro font-normal text-subtle">
        {PROVIDER_LABEL[m.provider ?? ""] ?? m.provider}
        {m.fallback && <StatusPill tone="warning">Model unavailable, template answer</StatusPill>}
      </p>
    </article>
  );
}

function ConversationList({ activeId, onNavigate }: { activeId?: number; onNavigate?: () => void }) {
  const q = useQuery({ queryKey: ["conversations"], queryFn: api.conversations });
  return (
    <nav aria-label="Previous questions" className="flex flex-col gap-1">
      <Link to="/copilot" onClick={onNavigate} className={cn("flex h-9 items-center gap-2 rounded-md px-2.5 t-small font-[560] hover:bg-sunken", !activeId && "bg-sunken")}>
        <MessageSquarePlus aria-hidden className="size-4" /> New question
      </Link>
      {q.isPending && <Skeleton className="h-24 w-full" />}
      {q.data?.map((c) => (
        <Link key={c.id} to={`/copilot/${c.id}`} onClick={onNavigate} aria-current={c.id === activeId ? "page" : undefined}
          className={cn("rounded-md px-2.5 py-1.5 hover:bg-sunken", c.id === activeId && "bg-sunken")}>
          <span className="block truncate t-small text-ink">{c.title}</span>
          <span className="block t-micro font-normal text-subtle">{relative(c.updated_at)}</span>
        </Link>
      ))}
    </nav>
  );
}

export function CopilotPage() {
  const { user } = useAuth();
  const params = useParams();
  const conversationId = params.conversationId ? Number(params.conversationId) : undefined;
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [listOpen, setListOpen] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const history = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api.conversation(conversationId!),
    enabled: conversationId !== undefined,
  });
  const ask = useMutation({
    mutationFn: (q: string) => api.ask(q, conversationId),
    onMutate: (q) => setPending(q),
    onSuccess: async (res) => {
      await qc.invalidateQueries({ queryKey: ["conversation", res.conversation_id] });
      qc.invalidateQueries({ queryKey: ["conversations"] });
      if (res.conversation_id !== conversationId) navigate(`/copilot/${res.conversation_id}`, { replace: !!conversationId });
    },
    onSettled: () => setPending(null),
  });
  useEffect(() => {
    // Braces matter: newer browsers return a Promise from scrollIntoView, and React
    // would treat any returned value as the effect's cleanup function.
    bottom.current?.scrollIntoView({ block: "end" });
  }, [history.data, pending]);

  const submit = (e?: FormEvent, text = question) => {
    e?.preventDefault();
    const q = text.trim();
    if (q.length < 2 || ask.isPending) return;
    setQuestion("");
    ask.mutate(q);
  };
  const messages = conversationId ? (history.data ?? []) : [];

  return (
    <div className="grid gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
      <aside className="hidden lg:block">
        <ConversationList activeId={conversationId} />
      </aside>
      <section aria-label="Ask HR" className="flex min-h-[calc(100dvh-var(--topbar-height)-4rem)] flex-col">
        <header className="pb-4">
          <h1 className="t-title">Ask HR</h1>
          <p className="mt-1.5 t-body text-muted measure">
            Answers come from your own HR record and the policy handbook, with the sources linked. It can't see anyone else's pay, leave or benefits, and it never makes HR decisions.
          </p>
          {/* The list sits beside the chat from lg up; below that it opens as a sheet. */}
          <Button variant="secondary" size="sm" className="mt-3 lg:hidden" onClick={() => setListOpen(true)}>
            <History aria-hidden className="size-4" /> Previous questions
          </Button>
        </header>
        <Dialog open={listOpen} onOpenChange={setListOpen} side title="Previous questions" description="Pick one to continue it, or start a new one.">
          <ConversationList activeId={conversationId} onNavigate={() => setListOpen(false)} />
        </Dialog>
        <div className="flex flex-1 flex-col gap-4" aria-live="polite">
          {conversationId && history.isPending && <Skeleton className="h-32 w-full" />}
          {history.isError && <ErrorState error={history.error} />}
          {!conversationId && !pending && (
            <div className="rounded-md border border-line bg-surface p-5">
              <p className="t-body font-[560]">Hi {user?.display_name.split(" ")[0]}, what would you like to know?</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => submit(undefined, s)} className="rounded-md border border-line-strong bg-surface px-3 py-1.5 text-left t-small hover:border-accent hover:text-accent">
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => <Message key={m.id} m={m} />)}
          {pending && (
            <>
              <div className="flex justify-end"><p className="max-w-[85%] rounded-lg rounded-br-sm bg-rail px-4 py-2.5 t-body text-rail-strong">{pending}</p></div>
              <Skeleton className="h-20 w-2/3" />
            </>
          )}
          {ask.isError && (
            <p role="alert" className="t-small text-danger">
              {ask.error instanceof ApiError ? ask.error.message : "The question could not be sent."}
            </p>
          )}
          <div ref={bottom} />
        </div>
        <form onSubmit={submit} className="sticky bottom-0 mt-4 flex items-end gap-2 bg-paper pb-1 pt-2">
          <label htmlFor="copilot-q" className="sr-only">Your question</label>
          <textarea
            id="copilot-q"
            rows={1}
            maxLength={500}
            value={question}
            placeholder="Ask a question about HR"
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) submit(e);
            }}
            className="min-h-11 flex-1 resize-none rounded-md border border-line-strong bg-surface px-3 py-2.5 t-body placeholder:text-subtle focus-visible:border-accent focus-visible:outline-2 focus-visible:outline-offset-0"
          />
          <Button type="submit" className="h-11 w-11 px-0" aria-label="Ask" loading={ask.isPending} disabled={question.trim().length < 2}>
            {!ask.isPending && <ArrowUp aria-hidden className="size-4" />}
          </Button>
        </form>
      </section>
    </div>
  );
}
