import { EmptyState } from "@/components/ui/States";
import type { LeaveBalanceRow, LeaveLedger, LeaveLedgerLine } from "@/services/hr/time";
import { LEAVE_TYPE, LEDGER_SOURCE, SIGNED_DAYS, formatDays } from "./weeks";

const when = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** One row per leave type: what is granted, used and left. The bar shows how much is used. */
export function BalanceList({ balances }: { balances: LeaveBalanceRow[] }) {
  if (balances.length === 0) {
    return <EmptyState title="No balances for this year">HR creates them in the yearly entitlement run.</EmptyState>;
  }
  return (
    <ul className="divide-y divide-line rounded-md border border-line bg-surface" aria-label="Leave balances">
      {balances.map((b) => {
        const used = Number(b.used_days);
        const entitled = Number(b.entitled_days);
        const share = entitled > 0 ? Math.min(100, (used / entitled) * 100) : 0;
        return (
          <li key={`${b.leave_type}-${b.year}`} className="enter grid gap-2 px-4 py-3 sm:grid-cols-[11rem_1fr_auto] sm:items-center sm:gap-6">
            <p className="t-body font-[560]">{LEAVE_TYPE[b.leave_type] ?? b.leave_type}</p>
            <div
              role="img"
              aria-label={`${formatDays(b.used_days)} of ${formatDays(b.entitled_days)} days used`}
              className="h-1.5 overflow-hidden rounded-sm bg-sunken"
            >
              <div className="h-full bg-neutral" style={{ width: `${share}%` }} />
            </div>
            <p className="t-body tabular sm:text-right">
              <span className="font-[560]">{formatDays(b.remaining_days)}</span>
              <span className="text-muted"> left of {formatDays(b.entitled_days)}</span>
            </p>
          </li>
        );
      })}
    </ul>
  );
}

function lineWhy(line: LeaveLedgerLine): string {
  const source = LEDGER_SOURCE[line.source] ?? line.source;
  return line.reason ? `${source}: ${line.reason}` : source;
}

/** Every change to the balances, newest first, with where it came from. */
export function LedgerList({ entries }: { entries: LeaveLedger["entries"] }) {
  if (entries.length === 0) {
    return <EmptyState title="No changes yet">Each booking, absence and adjustment appears here.</EmptyState>;
  }
  return (
    <ul className="divide-y divide-line rounded-md border border-line bg-surface" aria-label="Balance changes">
      {entries.map((l) => (
        <li key={l.id} className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-0.5 px-4 py-3">
          <p className="t-body">{lineWhy(l)}</p>
          <p className={`t-body font-[560] tabular text-right ${Number(l.delta_days) < 0 ? "text-ink" : "text-success"}`}>
            {SIGNED_DAYS(l.delta_days)} {Math.abs(Number(l.delta_days)) === 1 ? "day" : "days"}
          </p>
          <p className="t-small text-muted">
            {LEAVE_TYPE[l.leave_type] ?? l.leave_type} · {when.format(new Date(l.created_at))}
          </p>
        </li>
      ))}
    </ul>
  );
}
