import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Award } from "lucide-react";
import { useAuth } from "@/app/auth";
import { api, ApiError, type RecognitionInput } from "@/services/api";
import { Button } from "@/components/ui/Button";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { relative } from "@/features/requests/labels";

export const VALUES: Record<string, string> = {
  teamwork: "Teamwork",
  customer_focus: "Customer focus",
  ownership: "Ownership",
  learning: "Learning",
  integrity: "Integrity",
};

function GiveRecognition() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [to, setTo] = useState<number | null>(null);
  const [value, setValue] = useState<RecognitionInput["value"]>("teamwork");
  const [message, setMessage] = useState("");
  const people = useQuery({
    queryKey: ["employees", "recognition", search],
    queryFn: () => api.employees({ q: search, limit: 8, offset: 0 }),
    enabled: search.trim().length >= 2,
  });
  const send = useMutation({
    mutationFn: () => api.recognise({ to_employee_id: to!, value, message }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["recognition"] });
      toast({ tone: "success", title: `Sent to ${r.to_name}`, body: "They get a notification." });
      setMessage("");
      setTo(null);
      setSearch("");
    },
  });
  const options = (people.data?.items ?? []).filter((e) => e.id !== user?.employee_id);
  return (
    <Panel title="Recognise a colleague">
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (to) send.mutate(); }}>
        <TextField label="Colleague" placeholder="Type a name" value={search} onChange={(e) => { setSearch(e.target.value); setTo(null); }} />
        {search.trim().length >= 2 && !to && (
          <ul className="-mt-2 flex flex-col rounded-md border border-line bg-surface" aria-label="Matching colleagues">
            {options.map((e) => (
              <li key={e.id}>
                <button type="button" onClick={() => { setTo(e.id); setSearch(`${e.first_name} ${e.last_name}`); }} className="w-full px-3 py-2 text-left hover:bg-sunken">
                  <span className="t-small font-[560]">{e.first_name} {e.last_name}</span> <span className="t-small text-muted">{e.job_title}</span>
                </button>
              </li>
            ))}
            {people.data && options.length === 0 && <li className="px-3 py-2 t-small text-muted">Nobody found.</li>}
          </ul>
        )}
        <SelectField label="Value" value={value} onChange={(e) => setValue(e.target.value as RecognitionInput["value"])} options={Object.entries(VALUES).map(([v, l]) => ({ value: v, label: l }))} />
        <TextAreaField label="What did they do?" rows={3} maxLength={500} value={message} onChange={(e) => setMessage(e.target.value)} />
        {send.isError && <p role="alert" className="t-small text-danger">{send.error instanceof ApiError ? send.error.message : "Not sent."}</p>}
        <Button type="submit" className="w-fit" disabled={!to || message.trim().length < 3} loading={send.isPending}>Send recognition</Button>
      </form>
    </Panel>
  );
}

export function RecognitionPage() {
  const q = useQuery({ queryKey: ["recognition"], queryFn: api.recognitionFeed });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Recognition" description="Say thank you in public, tied to one of Corvane's values. Everyone at the company can read this feed." />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_360px]">
        <section aria-label="Recent recognition" className="flex flex-col gap-3">
          {q.isPending && <Skeleton className="h-40 w-full" />}
          {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
          {q.data?.length === 0 && <EmptyState title="No recognition yet">Be the first to thank a colleague.</EmptyState>}
          {q.data?.map((r) => (
            <article key={r.id} className="rounded-md border border-line bg-surface px-4 py-3">
              <p className="flex flex-wrap items-center gap-x-2 t-small text-muted">
                <Award aria-hidden className="size-4 text-accent" />
                <span><span className="font-[560] text-ink">{r.from_name}</span> recognised <span className="font-[560] text-ink">{r.to_name}</span> for {VALUES[r.value]?.toLowerCase() ?? r.value}</span>
                <span className="ml-auto text-subtle">{relative(r.created_at)}</span>
              </p>
              <p className="mt-1.5 t-body">{r.message}</p>
            </article>
          ))}
        </section>
        <GiveRecognition />
      </div>
    </div>
  );
}
