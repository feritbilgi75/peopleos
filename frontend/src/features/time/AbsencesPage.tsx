import { useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { SelectField, TextAreaField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { timeApi, type AbsenceRecord } from "@/services/hr/time";
import { EmployeePicker, FormMessage, errorText } from "./shared";
import { ABSENCE_KIND, dayShort, formatDays } from "./weeks";

const PAGE = 25;
type Kind = "sick" | "unpaid" | "unexcused";
const KINDS = (["sick", "unpaid", "unexcused"] as const).map((k) => ({ value: k, label: ABSENCE_KIND[k] ?? k }));
const kindTone = { sick: "warning", unpaid: "neutral", unexcused: "danger", leave: "info", absent: "neutral" } as const;

function RecordDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [person, setPerson] = useState<number | null>(null);
  const [kind, setKind] = useState<Kind>("sick");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [note, setNote] = useState("");
  const record = useMutation({
    mutationFn: () =>
      timeApi.recordAbsence({ employee_id: person as number, kind, start_date: start, end_date: end || start, note: note.trim() || null }),
    onSuccess: (a) => {
      void qc.invalidateQueries({ queryKey: ["time"] });
      toast({
        tone: "success",
        title: "Absence recorded",
        body: kind === "sick" ? `${formatDays(a.days)} sick days were taken off the balance.` : `${formatDays(a.days)} working days.`,
      });
      onOpenChange(false);
      setStart("");
      setEnd("");
      setNote("");
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    record.mutate();
  };
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Record an absence"
      description="Sick days come off the sick-leave balance. Unpaid and unexcused days do not."
      footer={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="absence-form" loading={record.isPending} disabled={person === null || !start}>Record absence</Button>
        </>
      }
    >
      <form id="absence-form" onSubmit={submit} className="flex flex-col gap-4">
        <EmployeePicker value={person} onChange={setPerson} />
        <SelectField label="Kind" value={kind} onChange={(e) => setKind(e.target.value as Kind)} options={KINDS} />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="First day" type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
          <TextField label="Last day" type="date" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} hint="Leave empty for one day." />
        </div>
        <TextAreaField label="Note (optional)" rows={2} maxLength={255} value={note} onChange={(e) => setNote(e.target.value)} />
        {record.isError && <FormMessage>{errorText(record.error)}</FormMessage>}
      </form>
    </Dialog>
  );
}

export function AbsencesPage() {
  const thisYear = new Date().getUTCFullYear();
  const [open, setOpen] = useState(false);
  const [person, setPerson] = useState<number | null>(null);
  const [year, setYear] = useState(thisYear);
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ["time", "absences", person, year, offset],
    queryFn: () => timeApi.absences({ employee_id: person ?? undefined, year, limit: PAGE, offset }),
    placeholderData: keepPreviousData,
  });
  const columns: Column<AbsenceRecord>[] = [
    { key: "who", header: "Person", cell: (a) => <span className="font-[560]">{a.employee_name}</span> },
    {
      key: "kind",
      header: "Kind",
      cell: (a) => <StatusPill tone={kindTone[a.kind as keyof typeof kindTone] ?? "neutral"}>{ABSENCE_KIND[a.kind] ?? a.kind}</StatusPill>,
    },
    {
      key: "dates",
      header: "Dates",
      className: "tabular whitespace-nowrap",
      cell: (a) => (a.start_date === a.end_date ? dayShort(a.start_date) : `${dayShort(a.start_date)} – ${dayShort(a.end_date)}`),
    },
    { key: "days", header: "Days", className: "tabular", cell: (a) => formatDays(a.days) },
    { key: "note", header: "Note", hideOnMobile: true, cell: (a) => <span className="t-small text-muted">{a.note ?? ""}</span> },
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Absences"
        description="Sickness and other absence for every employee. Managers see only that someone was absent."
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus aria-hidden className="size-4" />
            Record absence
          </Button>
        }
      />
      <div className="grid items-start gap-4 sm:grid-cols-[minmax(0,26rem)_10rem]">
        <div className="flex flex-col gap-2">
          <EmployeePicker label="Person" value={person} onChange={(id) => { setPerson(id); setOffset(0); }} hint="Leave empty to see everyone." />
          {person !== null && (
            <Button variant="ghost" size="sm" className="self-start" onClick={() => { setPerson(null); setOffset(0); }}>Show everyone</Button>
          )}
        </div>
        <SelectField
          label="Year"
          value={String(year)}
          onChange={(e) => { setYear(Number(e.target.value)); setOffset(0); }}
          options={[thisYear - 2, thisYear - 1, thisYear].map((y) => ({ value: String(y), label: String(y) }))}
        />
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <div className="enter">
          <DataTable caption="Absences" columns={columns} rows={q.data?.items} loading={q.isPending} rowKey={(a) => a.id} emptyText="No absences in this year." />
          {q.data && <Pagination total={q.data.total} limit={PAGE} offset={offset} onChange={setOffset} />}
        </div>
      )}
      <RecordDialog open={open} onOpenChange={setOpen} />
    </div>
  );
}
