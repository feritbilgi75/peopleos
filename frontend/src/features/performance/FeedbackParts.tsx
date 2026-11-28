import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { Pagination } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, Segmented, TextAreaField } from "@/components/ui/Fields";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { performanceApi, type Note, type NoteBox, type PendingRequest } from "@/services/talent/performance";
import { CycleSelect, FormMessage, RatingInputs, errorText, formatDate, useCycles, useSelectedCycle } from "./shared";

export const MIN_PROVIDERS = 3;
export const MAX_PROVIDERS = 8;
export const NOTE_LIMIT = 1000;
export const NOTES_PAGE = 30;
export const ANONYMOUS_NOTE = "Your answer is anonymous. Nothing links it to you.";

export interface Person {
  id: number;
  name: string;
}

const fullName = (e: { first_name: string; last_name: string }) => `${e.first_name} ${e.last_name}`;

/** Search the directory by name or job title. Shared by the pickers below. */
function usePeople(q: string) {
  return useQuery({
    queryKey: ["performance", "people", q],
    queryFn: () => api.employees({ q: q.trim() || undefined, limit: 30, offset: 0 }),
    staleTime: 30_000,
  });
}

/** Find one person by name, then choose them from a list. */
export function PersonPicker({
  value,
  onChange,
  label = "Person",
}: {
  value: number | null;
  onChange: (id: number | null) => void;
  label?: string;
}) {
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<{ value: string; label: string } | null>(null);
  const found = usePeople(q);
  const items = found.data?.items ?? [];
  const options = items.map((e) => ({ value: String(e.id), label: `${fullName(e)}, ${e.job_title}` }));
  // Keep the chosen person in the list while the search changes under them.
  if (value !== null && chosen && String(value) === chosen.value && !options.some((o) => o.value === chosen.value)) options.unshift(chosen);
  return (
    <div className="flex flex-col gap-3">
      <TextField
        label={`Find ${label.toLowerCase()}`}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Type a name or job title"
        autoComplete="off"
      />
      <SelectField
        label={label}
        value={value === null ? "" : String(value)}
        onChange={(e) => {
          const picked = options.find((o) => o.value === e.target.value) ?? null;
          setChosen(picked);
          onChange(picked ? Number(picked.value) : null);
        }}
        placeholder={found.isPending ? "Loading people…" : items.length === 0 ? "No one matches" : "Choose a person"}
        options={options}
        disabled={found.isPending && options.length === 0}
      />
    </div>
  );
}

/** Search for people and collect them as chips. At most `max` can be added. */
export function PeopleChooser({
  selected,
  onChange,
  excludeIds,
  max,
}: {
  selected: Person[];
  onChange: (next: Person[]) => void;
  excludeIds: number[];
  max: number;
}) {
  const [q, setQ] = useState("");
  const found = usePeople(q);
  const results = (found.data?.items ?? []).filter((e) => !excludeIds.includes(e.id));
  const full = selected.length >= max;
  return (
    <div className="flex flex-col gap-3">
      <TextField label="Find people" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type a name or job title" autoComplete="off" />
      {found.isPending && <Skeleton className="h-20 w-full" />}
      {found.isError && <ErrorState error={found.error} onRetry={() => void found.refetch()} />}
      {found.data && results.length === 0 && <p className="t-small text-muted">No one matches.</p>}
      {results.length > 0 && (
        <ul aria-label="People found" className="max-h-44 divide-y divide-line overflow-y-auto rounded-md border border-line">
          {results.map((e) => {
            const added = selected.some((p) => p.id === e.id);
            return (
              <li key={e.id} className="flex items-center justify-between gap-3 px-3 py-1.5">
                <span className="min-w-0 t-small">
                  <span className="font-[550]">{fullName(e)}</span>
                  <span className="text-muted">, {e.job_title}</span>
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  aria-label={`Add ${fullName(e)}`}
                  disabled={added || full}
                  onClick={() => onChange([...selected, { id: e.id, name: fullName(e) }])}
                >
                  <Plus aria-hidden className="size-4" />
                  {added ? "Added" : "Add"}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
      <div className="flex flex-col gap-2">
        <p className="t-small text-muted tabular" aria-live="polite">
          {selected.length} chosen. {MIN_PROVIDERS} to {max} people.
        </p>
        {selected.length > 0 && (
          <ul aria-label="Chosen people" className="flex flex-wrap gap-1.5">
            {selected.map((p) => (
              <li key={p.id} className="enter inline-flex items-center gap-1 rounded-sm border border-line bg-sunken py-0.5 pl-2 pr-0.5 t-small">
                {p.name}
                <button
                  type="button"
                  aria-label={`Remove ${p.name}`}
                  onClick={() => onChange(selected.filter((x) => x.id !== p.id))}
                  className="grid size-6 place-items-center rounded-sm text-muted hover:bg-surface hover:text-ink"
                >
                  <X aria-hidden className="size-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/** Rate a colleague on the five competencies. The answer is anonymous. */
export function AnswerDialog({ request, onClose }: { request: PendingRequest; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const [comments, setComments] = useState("");
  const meta = useQuery({
    queryKey: ["performance", "feedback-meta", request.cycle_id],
    queryFn: () => performanceApi.myReview(request.cycle_id),
    staleTime: 5 * 60_000,
  });
  const respond = useMutation({
    mutationFn: () => performanceApi.respond(request.id, ratings, comments.trim()),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["performance", "feedback"] });
      toast({ tone: "success", title: "Answer sent", body: `Thank you. Your feedback for ${request.subject_name} is anonymous.` });
      onClose();
    },
    // A 409 means the request was already answered: refresh the list so it drops out.
    onError: () => void qc.invalidateQueries({ queryKey: ["performance", "feedback", "mine"] }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    respond.mutate();
  };
  const ready = Object.keys(ratings).length > 0;
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`Feedback for ${request.subject_name}`}
      description={`${request.subject_job_title}. ${request.cycle_name}.`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="feedback-answer-form" loading={respond.isPending} disabled={!ready || !meta.data}>
            Send answer
          </Button>
        </>
      }
    >
      <form id="feedback-answer-form" onSubmit={submit} className="flex flex-col gap-5">
        <p className="t-small text-muted">{ANONYMOUS_NOTE} Rate at least one competency.</p>
        {meta.isPending && <Skeleton className="h-40 w-full" />}
        {meta.isError && <ErrorState error={meta.error} onRetry={() => void meta.refetch()} />}
        {meta.data && (
          <RatingInputs competencies={meta.data.competencies} scale={meta.data.scale} value={ratings} onChange={setRatings} idPrefix="answer" />
        )}
        <TextAreaField
          label="Comments (optional)"
          value={comments}
          onChange={(e) => setComments(e.target.value)}
          maxLength={NOTE_LIMIT}
          rows={4}
          hint={`${comments.length} of ${NOTE_LIMIT} characters. Write about the work, not the person.`}
        />
        {respond.isError && <FormMessage>{errorText(respond.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

/** Ask three to eight colleagues for feedback about yourself or someone you manage. */
export function RequestDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { user, can } = useAuth();
  const cycles = useCycles();
  const open = (cycles.data ?? []).filter((c) => c.open_actions.includes("feedback"));
  const [chosen, setChosen] = useState("");
  const cycle = useSelectedCycle(open, chosen);
  const [who, setWho] = useState<"me" | "other">("me");
  const [other, setOther] = useState<number | null>(null);
  const [providers, setProviders] = useState<Person[]>([]);
  const [due, setDue] = useState("");
  const myId = user?.employee_id ?? null;
  const subjectId = who === "me" ? myId : other;
  const picked = providers.filter((p) => p.id !== subjectId);
  const create = useMutation({
    mutationFn: () =>
      performanceApi.requestFeedback({
        cycle_id: (cycle as { id: number }).id,
        subject_employee_id: who === "me" ? undefined : other,
        provider_employee_ids: picked.map((p) => p.id),
        due_on: due || null,
      }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["performance", "feedback"] });
      toast({ tone: "success", title: "Requests sent", body: `${r.created} people were asked. Their answers stay anonymous.` });
      onClose();
    },
  });
  const ready = !!cycle && subjectId !== null && picked.length >= MIN_PROVIDERS && picked.length <= MAX_PROVIDERS;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) create.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Ask for 360 feedback"
      description={`Ask ${MIN_PROVIDERS} to ${MAX_PROVIDERS} people. They answer anonymously.`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="feedback-request-form" loading={create.isPending} disabled={!ready}>
            Send requests
          </Button>
        </>
      }
    >
      <form id="feedback-request-form" onSubmit={submit} className="flex flex-col gap-5">
        {cycles.isPending && <Skeleton className="h-16 w-full" />}
        {cycles.isError && <ErrorState error={cycles.error} onRetry={() => void cycles.refetch()} />}
        {cycles.data && open.length === 0 && (
          <p className="t-body text-muted">No review cycle is open for feedback right now. Ask HR when the next one opens.</p>
        )}
        {open.length > 0 && (
          <>
            <CycleSelect cycles={open} value={chosen} onChange={setChosen} />
            {can("performance:review:team") && (
              <SelectField
                label="Who is it about?"
                value={who}
                onChange={(e) => setWho(e.target.value as "me" | "other")}
                options={[
                  { value: "me", label: "Me" },
                  { value: "other", label: "Someone I manage" },
                ]}
              />
            )}
            {who === "other" && <PersonPicker label="Person you manage" value={other} onChange={setOther} />}
            <PeopleChooser selected={picked} onChange={setProviders} excludeIds={subjectId === null ? [] : [subjectId]} max={MAX_PROVIDERS} />
            <TextField label="Answer by (optional)" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
          </>
        )}
        {create.isError && <FormMessage>{errorText(create.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

const KIND_TONE: Record<string, { label: string; tone: Tone }> = {
  note: { label: "Note", tone: "neutral" },
  recognition: { label: "Recognition", tone: "success" },
};
const VISIBILITY_TONE: Record<string, { label: string; tone: Tone }> = {
  private: { label: "Private", tone: "neutral" },
  shared: { label: "Shared on the wall", tone: "info" },
};

function NoteItem({ note }: { note: Note }) {
  const kind = KIND_TONE[note.kind] ?? { label: note.kind, tone: "neutral" as Tone };
  const visibility = VISIBILITY_TONE[note.visibility] ?? { label: note.visibility, tone: "neutral" as Tone };
  return (
    <li className="enter flex flex-col gap-1.5 px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p className="t-body font-[560]">
          {note.from_name} <span className="font-normal text-muted">to</span> {note.to_name}
        </p>
        <StatusPill tone={kind.tone}>{kind.label}</StatusPill>
        <StatusPill tone={visibility.tone}>{visibility.label}</StatusPill>
        <p className="t-small text-subtle tabular">{formatDate(note.created_at)}</p>
      </div>
      <p className="t-body whitespace-pre-line measure">{note.text}</p>
    </li>
  );
}

function NoteForm() {
  const qc = useQueryClient();
  const toast = useToast();
  const [to, setTo] = useState<number | null>(null);
  const [kind, setKind] = useState<"note" | "recognition">("note");
  const [visibility, setVisibility] = useState<"private" | "shared">("private");
  const [text, setText] = useState("");
  const send = useMutation({
    mutationFn: () => performanceApi.createNote({ to_employee_id: to as number, text: text.trim(), visibility, kind }),
    onSuccess: (n) => {
      void qc.invalidateQueries({ queryKey: ["performance", "feedback", "notes"] });
      toast({ tone: "success", title: kind === "recognition" ? "Recognition sent" : "Note sent", body: `For ${n.to_name}.` });
      setText("");
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send.mutate();
  };
  const ready = to !== null && text.trim().length > 0;
  return (
    <form onSubmit={submit} aria-label="Write a note" className="flex flex-col gap-4 rounded-md border border-line bg-surface p-5">
      <h3 className="t-heading">Write a note</h3>
      <PersonPicker label="To" value={to} onChange={setTo} />
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          label="Kind"
          value={kind}
          onChange={(e) => setKind(e.target.value as "note" | "recognition")}
          options={[
            { value: "note", label: "Note" },
            { value: "recognition", label: "Recognition" },
          ]}
        />
        <SelectField
          label="Who can see it"
          value={visibility}
          onChange={(e) => setVisibility(e.target.value as "private" | "shared")}
          options={[
            { value: "private", label: "Private: you, them and their managers" },
            { value: "shared", label: "Shared: everyone, on the wall" },
          ]}
        />
      </div>
      <TextAreaField
        label="Your note"
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={NOTE_LIMIT}
        rows={4}
        hint={`${text.length} of ${NOTE_LIMIT} characters`}
      />
      {send.isError && <FormMessage>{errorText(send.error)}</FormMessage>}
      <div>
        <Button type="submit" loading={send.isPending} disabled={!ready}>Send note</Button>
      </div>
    </form>
  );
}

const BOX_EMPTY: Record<NoteBox, string> = {
  received: "No one has written you a note yet.",
  sent: "You have not written any notes yet.",
  team: "No notes about your team yet.",
  shared: "The wall is empty. Be the first to recognise someone.",
};

/** Write a note, then read the boxes. Private notes reach the author, the person and their managers. */
export function NotesSection() {
  const { can } = useAuth();
  const [box, setBox] = useState<NoteBox>("received");
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ["performance", "feedback", "notes", box, offset],
    queryFn: () => performanceApi.notes(box, NOTES_PAGE, offset),
  });
  const boxes: { value: NoteBox; label: string }[] = [
    { value: "received", label: "Received" },
    { value: "sent", label: "Sent" },
    ...(can("performance:review:team") ? [{ value: "team" as NoteBox, label: "Team" }] : []),
    { value: "shared", label: "Shared wall" },
  ];
  return (
    <div className="flex flex-col gap-6">
      <NoteForm />
      <div className="flex flex-col gap-3">
        <Segmented
          label="Note box"
          value={box}
          onChange={(v) => {
            setBox(v);
            setOffset(0);
          }}
          options={boxes}
        />
        <div role="tabpanel" aria-label={`${boxes.find((b) => b.value === box)?.label} notes`} className="flex flex-col gap-3">
          {q.isPending && <Skeleton className="h-32 w-full" />}
          {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
          {q.data && q.data.items.length === 0 && <EmptyState title="Nothing here">{BOX_EMPTY[box]}</EmptyState>}
          {q.data && q.data.items.length > 0 && (
            <>
              <ul key={`${box}-${offset}`} aria-label="Notes" className="divide-y divide-line rounded-md border border-line bg-surface">
                {q.data.items.map((n) => (
                  <NoteItem key={n.id} note={n} />
                ))}
              </ul>
              {q.data.total > NOTES_PAGE && <Pagination total={q.data.total} limit={NOTES_PAGE} offset={offset} onChange={setOffset} />}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
