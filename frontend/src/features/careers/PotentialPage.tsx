import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog, Dialog } from "@/components/ui/Dialog";
import { Segmented, TextAreaField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { careerApi, type CareerCriterion, type CareerNomination, type CareerSuggestion } from "@/services/talent/career";
import { CareerLinks, FormMessage, KEY, NominationPill, PersonPicker, errorText, formatDate } from "./shared";

type View = "suggestions" | "nominations";
const MIN_TEXT = 10;

/** The rule's reasons, one line per criterion. Status is text on the pill, not colour alone. */
function Criteria({ items }: { items: CareerCriterion[] }) {
  return (
    <ul className="flex flex-col gap-1.5">
      {items.map((c) => (
        <li key={c.key} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <StatusPill tone={c.met ? "success" : "neutral"} className="shrink-0">{c.met ? "Met" : c.has_data ? "Not met" : "No data"}</StatusPill>
          <span className="t-small min-w-0">
            <span className="font-[600]">{c.label}.</span> <span className="text-muted">{c.detail}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Reason for a nomination. The person is fixed (a suggestion row) or picked (HR, anyone). */
function NominateDialog({ person, onClose }: { person: { id: number; name: string } | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [picked, setPicked] = useState<number | null>(person?.id ?? null);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => careerApi.nominate(picked as number, reason.trim()),
    onSuccess: (n) => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Nomination sent to HR", body: `${n.employee_name} counts as high potential only after HR confirms it.` });
      onClose();
    },
    onError: (e) => setMessage(errorText(e)),
  });
  const submit = () => {
    if (picked === null) return setMessage("Choose the person you nominate.");
    if (reason.trim().length < MIN_TEXT) return setMessage(`Write a reason of at least ${MIN_TEXT} characters.`);
    setMessage(null);
    save.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={person ? `Nominate ${person.name}` : "Nominate someone"}
      description="A nomination is a proposal. HR confirms or declines it, and the nominator cannot do that."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={save.isPending} onClick={submit}>Send nomination</Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {!person && <PersonPicker value={picked} onChange={setPicked} label="Person to nominate" />}
        <TextAreaField label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} rows={4} hint={`${MIN_TEXT} to 500 characters. Say what you have seen, in your own words.`} />
        {message && <FormMessage>{message}</FormMessage>}
      </div>
    </Dialog>
  );
}

function SuggestionRow({ s, onNominate }: { s: CareerSuggestion; onNominate: (s: CareerSuggestion) => void }) {
  return (
    <li className="enter border-b border-line px-5 py-4 last:border-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-[600]">{s.name}</p>
          <p className="t-small text-muted">{s.job_title} · {s.department_name}</p>
        </div>
        <div className="flex items-center gap-3">
          <span className="t-small tabular">{s.met_count} of 3 criteria met</span>
          {s.nomination_status === "nominated" || s.nomination_status === "confirmed" ? (
            <NominationPill status={s.nomination_status} />
          ) : (
            <Button size="sm" variant="secondary" aria-label={`Nominate ${s.name}`} onClick={() => onNominate(s)}>Nominate</Button>
          )}
        </div>
      </div>
      <div className="mt-3"><Criteria items={s.criteria} /></div>
    </li>
  );
}

function Suggestions({ hr }: { hr: boolean }) {
  const [all, setAll] = useState(false);
  const [nominating, setNominating] = useState<{ id: number; name: string } | "someone" | null>(null);
  const q = useQuery({ queryKey: [...KEY, "suggestions", all], queryFn: () => careerApi.suggestions({ only_suggested: !all }) });
  return (
    <div className="enter flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 t-body">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} className="size-4" />
          Also show people who meet fewer than two criteria
        </label>
        {hr && <Button variant="secondary" onClick={() => setNominating("someone")}>Nominate someone else</Button>}
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : q.data.items.length === 0 ? (
        <EmptyState title={all ? "No one to show" : "No suggestions right now"}>
          {all ? "There are no people in your scope." : "No one meets two of the three criteria. Tick the box above to see everyone, or nominate someone yourself."}
        </EmptyState>
      ) : (
        <>
          <p className="t-small text-muted measure">
            {q.data.advice} Showing {q.data.items.length} of {q.data.total}.
          </p>
          <ul className="rounded-md border border-line bg-surface">
            {q.data.items.map((s) => (
              <SuggestionRow key={s.employee_id} s={s} onNominate={(x) => setNominating({ id: x.employee_id, name: x.name })} />
            ))}
          </ul>
        </>
      )}
      {nominating !== null && <NominateDialog person={nominating === "someone" ? null : nominating} onClose={() => setNominating(null)} />}
    </div>
  );
}

function DecideDialog({ n, decision, onClose }: { n: CareerNomination; decision: "confirmed" | "declined"; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [note, setNote] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const confirm = decision === "confirmed";
  const save = useMutation({
    mutationFn: () => careerApi.decide(n.id, decision, note.trim()),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: confirm ? "High potential confirmed" : "Nomination declined", body: "The nominator is told." });
      onClose();
    },
    onError: (e) => setMessage(errorText(e)),
  });
  const submit = () => {
    if (note.trim().length < MIN_TEXT) return setMessage(`Write a reason of at least ${MIN_TEXT} characters.`);
    setMessage(null);
    save.mutate();
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`${confirm ? "Confirm" : "Decline"} ${n.employee_name}`}
      description={`${n.met_count} of 3 criteria were met when ${n.nominated_by_name} nominated this person. The rule only advises: your decision counts.`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={save.isPending} onClick={submit}>{confirm ? "Confirm high potential" : "Decline nomination"}</Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <Criteria items={n.criteria} />
        <TextAreaField label="Reason for your decision" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} rows={4} hint={`Required. ${MIN_TEXT} to 500 characters.`} />
        {message && <FormMessage>{message}</FormMessage>}
      </div>
    </Dialog>
  );
}

function Nominations() {
  const qc = useQueryClient();
  const toast = useToast();
  const [deciding, setDeciding] = useState<{ n: CareerNomination; decision: "confirmed" | "declined" } | null>(null);
  const [withdrawing, setWithdrawing] = useState<CareerNomination | null>(null);
  const q = useQuery({ queryKey: [...KEY, "nominations"], queryFn: () => careerApi.nominations() });
  const withdraw = useMutation({
    mutationFn: (id: number) => careerApi.withdraw(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Nomination withdrawn" });
      setWithdrawing(null);
    },
    onError: (e) => toast({ tone: "error", title: "Could not withdraw", body: errorText(e) }),
  });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (q.data?.length === 0) {
    return <EmptyState title="No nominations yet">When you nominate someone from the suggestions, they show up here with HR's decision.</EmptyState>;
  }
  const columns: Column<CareerNomination>[] = [
    {
      key: "who",
      header: "Person",
      cell: (n) => (
        <div className="min-w-0">
          <p className="font-[550]">{n.employee_name}</p>
          <p className="t-small text-muted">{n.job_title}</p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      cell: (n) => (
        <div className="flex flex-col items-start gap-1">
          <NominationPill status={n.status} />
          {n.decided_at && <span className="t-small text-muted">{n.decided_by_name}, {formatDate(n.decided_at)}</span>}
        </div>
      ),
    },
    {
      key: "why",
      header: "Reason and rule result",
      hideOnMobile: true,
      cell: (n) => (
        <details className="min-w-0">
          <summary className="cursor-pointer t-small font-[550]">{n.met_count} of 3 criteria met · nominated by {n.nominated_by_name}</summary>
          <p className="mt-2 t-small text-muted measure">Reason: {n.reason}</p>
          {n.decision_note && <p className="mt-1 t-small text-muted measure">HR: {n.decision_note}</p>}
          <div className="mt-2 pb-2"><Criteria items={n.criteria} /></div>
        </details>
      ),
    },
    {
      key: "actions",
      header: "",
      className: "text-right",
      cell: (n) => (
        <span className="inline-flex flex-wrap justify-end gap-2">
          {n.can_decide && (
            <>
              <Button size="sm" aria-label={`Confirm ${n.employee_name}`} onClick={() => setDeciding({ n, decision: "confirmed" })}>Confirm</Button>
              <Button size="sm" variant="secondary" aria-label={`Decline ${n.employee_name}`} onClick={() => setDeciding({ n, decision: "declined" })}>Decline</Button>
            </>
          )}
          {n.can_withdraw && (
            <Button size="sm" variant="ghost" aria-label={`Withdraw nomination of ${n.employee_name}`} onClick={() => setWithdrawing(n)}>Withdraw</Button>
          )}
        </span>
      ),
    },
  ];
  return (
    <div className="enter flex flex-col gap-3">
      <DataTable caption="Nominations" columns={columns} rows={q.data} rowKey={(n) => n.id} loading={q.isPending} />
      <p className="t-small text-muted measure">A nomination counts only after HR confirms it. The person who nominated cannot decide it, and nobody decides their own.</p>
      {deciding && <DecideDialog key={deciding.n.id} n={deciding.n} decision={deciding.decision} onClose={() => setDeciding(null)} />}
      <ConfirmDialog
        open={withdrawing !== null}
        onOpenChange={(o) => !o && setWithdrawing(null)}
        title="Withdraw this nomination?"
        body={withdrawing ? `${withdrawing.employee_name} will no longer be proposed as high potential.` : ""}
        confirmLabel="Withdraw"
        destructive
        busy={withdraw.isPending}
        onConfirm={() => withdrawing && withdraw.mutate(withdrawing.id)}
      />
    </div>
  );
}

/** /careers/potential: rule-based suggestions with reasons, nominations and HR decisions. */
export function PotentialPage() {
  const { can } = useAuth();
  const [view, setView] = useState<View>("suggestions");
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="High potential"
        description="Three plain rules point to people worth a closer look. A person is flagged only when someone nominates them and HR confirms."
      />
      <CareerLinks current="potential" can={can} />
      <Segmented
        label="Potential views"
        value={view}
        onChange={setView}
        options={[
          { value: "suggestions", label: "Suggestions" },
          { value: "nominations", label: "Nominations" },
        ]}
      />
      {view === "suggestions" ? <Suggestions hr={can("career:manage")} /> : <Nominations />}
    </div>
  );
}
