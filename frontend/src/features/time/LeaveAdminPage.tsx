import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlayCircle } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Dialog";
import { SelectField } from "@/components/ui/Fields";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { TextField } from "@/components/ui/TextField";
import { useToast } from "@/components/ui/Toast";
import { timeApi, type EntitlementResult } from "@/services/hr/time";
import { BalanceList, LedgerList } from "./LeaveViews";
import { EmployeePicker, FormMessage, errorText } from "./shared";
import { LEAVE_TYPE } from "./weeks";

type LeaveType = "annual" | "sick" | "personal";
const TYPES = (Object.keys(LEAVE_TYPE) as LeaveType[]).map((t) => ({ value: t, label: LEAVE_TYPE[t] ?? t }));

function AdjustPanel() {
  const qc = useQueryClient();
  const toast = useToast();
  const thisYear = new Date().getUTCFullYear();
  const [person, setPerson] = useState<number | null>(null);
  const [year, setYear] = useState(thisYear);
  const [type, setType] = useState<LeaveType>("annual");
  const [days, setDays] = useState("");
  const [reason, setReason] = useState("");
  const ledger = useQuery({
    queryKey: ["time", "ledger", person, year],
    queryFn: () => timeApi.ledger(person as number, year),
    enabled: person !== null,
  });
  const adjust = useMutation({
    mutationFn: () => timeApi.adjust({ employee_id: person as number, leave_type: type, year, delta_days: Number(days), reason: reason.trim() }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["time", "ledger"] });
      toast({ tone: "success", title: "Balance adjusted", body: "The change is in the ledger below." });
      setDays("");
      setReason("");
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    adjust.mutate();
  };
  const ready = person !== null && days !== "" && Number(days) !== 0 && reason.trim().length >= 5;
  return (
    <Panel title="Adjust a balance" description="Add days with a positive number, take days with a negative one. A reason is required.">
      <div className="flex flex-col gap-6">
        <div className="grid items-start gap-4 sm:grid-cols-[minmax(0,26rem)_10rem]">
          <EmployeePicker value={person} onChange={setPerson} />
          <SelectField
            label="Year"
            value={String(year)}
            onChange={(e) => setYear(Number(e.target.value))}
            options={[thisYear - 1, thisYear, thisYear + 1].map((y) => ({ value: String(y), label: String(y) }))}
          />
        </div>
        {person !== null && (
          <>
            {ledger.isPending && <Skeleton className="h-24 w-full" />}
            {ledger.isError && <ErrorState error={ledger.error} onRetry={() => void ledger.refetch()} />}
            {ledger.data && (
              <div className="enter flex flex-col gap-4">
                <h3 className="t-heading">{ledger.data.employee_name}</h3>
                <BalanceList balances={ledger.data.balances} />
              </div>
            )}
            <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2" aria-label="Adjustment">
              <SelectField label="Leave type" value={type} onChange={(e) => setType(e.target.value as LeaveType)} options={TYPES} />
              <TextField label="Days (+ or −)" type="number" inputMode="decimal" step={0.5} min={-60} max={60} value={days} onChange={(e) => setDays(e.target.value)} placeholder="For example 2 or -1.5" />
              <TextField className="sm:col-span-2" label="Reason" value={reason} maxLength={255} onChange={(e) => setReason(e.target.value)} hint="At least 5 characters. It is kept in the ledger." />
              {adjust.isError && <div className="sm:col-span-2"><FormMessage>{errorText(adjust.error)}</FormMessage></div>}
              <div className="sm:col-span-2">
                <Button type="submit" loading={adjust.isPending} disabled={!ready}>Save adjustment</Button>
              </div>
            </form>
            {ledger.data && (
              <div className="flex flex-col gap-3">
                <h3 className="t-heading">What changed in {year}</h3>
                <LedgerList entries={ledger.data.entries} />
              </div>
            )}
          </>
        )}
      </div>
    </Panel>
  );
}

function EntitlementPanel() {
  const qc = useQueryClient();
  const toast = useToast();
  const thisYear = new Date().getUTCFullYear();
  const [year, setYear] = useState(thisYear + 1);
  const [confirm, setConfirm] = useState(false);
  const [result, setResult] = useState<EntitlementResult | null>(null);
  const run = useMutation({
    mutationFn: () => timeApi.runEntitlements(year),
    onSuccess: (r) => {
      setResult(r);
      setConfirm(false);
      void qc.invalidateQueries({ queryKey: ["time", "ledger"] });
      toast({ tone: "success", title: r.created > 0 ? "Entitlements created" : "Nothing to create", body: `${r.created} new, ${r.existing} already there.` });
    },
  });
  return (
    <Panel title="Yearly entitlement" description="Gives everyone who works here the days for a year: 14, 20 or 26 annual days by years of service, 10 sick and 3 personal. Running it twice changes nothing.">
      <div className="flex flex-wrap items-end gap-4">
        <SelectField
          label="Year"
          className="w-40"
          value={String(year)}
          onChange={(e) => { setYear(Number(e.target.value)); setResult(null); }}
          options={[thisYear, thisYear + 1].map((y) => ({ value: String(y), label: String(y) }))}
        />
        <Button variant="secondary" onClick={() => setConfirm(true)}>
          <PlayCircle aria-hidden className="size-4" />
          Run entitlement
        </Button>
      </div>
      {result && (
        <p role="status" className="enter mt-4 t-body">
          For {result.year}: <span className="font-[560] tabular">{result.created}</span> balances created, <span className="tabular">{result.existing}</span> already existed.
        </p>
      )}
      {run.isError && <div className="mt-4"><FormMessage>{errorText(run.error)}</FormMessage></div>}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={`Run the ${year} entitlement?`}
        body="Missing balances are created for everyone who has not left. Existing balances are not touched."
        confirmLabel="Run entitlement"
        busy={run.isPending}
        onConfirm={() => run.mutate()}
      />
    </Panel>
  );
}

export function LeaveAdminPage() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Leave administration" description="Correct a balance and prepare the next year. Every change is written to the ledger and the audit log." />
      <AdjustPanel />
      <EntitlementPanel />
    </div>
  );
}
