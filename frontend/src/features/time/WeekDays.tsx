import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { StatusPill } from "@/components/ui/StatusPill";
import type { TimeDay, TimeEntry } from "@/services/hr/time";
import { clockTime, dayName, dayShort, formatMinutes } from "./weeks";

function EntryLine({ entry, day, onDelete }: { entry: TimeEntry; day: string; onDelete?: (id: number) => void }) {
  const from = entry.clock_in ? clockTime(entry.clock_in) : "";
  const to = entry.clock_out ? clockTime(entry.clock_out) : null;
  const label = to ? `${from} to ${to}` : `${from}, still running`;
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span className="t-body tabular">{to ? `${from} – ${to}` : `${from} – now`}</span>
      {to ? (
        <span className="t-small tabular text-muted">{formatMinutes(entry.minutes)}</span>
      ) : (
        <StatusPill tone="info">Running</StatusPill>
      )}
      <span className="t-small text-subtle">{entry.source === "clock" ? "Clocked" : "Typed in"}</span>
      {onDelete && (
        <Button
          variant="ghost"
          size="sm"
          className="-my-1 ml-auto"
          aria-label={`Remove ${label} on ${dayName(day)}`}
          onClick={() => onDelete(entry.id)}
        >
          <Trash2 aria-hidden className="size-4" />
        </Button>
      )}
    </li>
  );
}

/** Monday to Sunday with the hours of each day. Read-only unless `onAdd` and `onDelete` are given. */
export function WeekDays({
  days,
  today,
  onAdd,
  onDelete,
}: {
  days: TimeDay[];
  /** ISO date of today; days after it cannot take hours. */
  today: string;
  onAdd?: (day: string) => void;
  onDelete?: (id: number) => void;
}) {
  return (
    <ul className="divide-y divide-line" aria-label="Hours by day">
      {days.map((d) => {
        const weekend = new Date(`${d.day}T00:00:00Z`).getUTCDay() % 6 === 0;
        return (
          <li key={d.day} className="grid gap-2 py-3 sm:grid-cols-[8rem_1fr_auto] sm:items-start sm:gap-4">
            <div>
              <p className={weekend ? "t-body font-[560] text-muted" : "t-body font-[560]"}>{dayName(d.day)}</p>
              <p className="t-small text-muted">{dayShort(d.day)}</p>
            </div>
            {d.entries.length === 0 ? (
              <p className="t-small text-subtle sm:pt-0.5">{weekend ? "Weekend" : "No hours"}</p>
            ) : (
              <ul className="flex flex-col gap-1.5">
                {d.entries.map((e) => (
                  <EntryLine key={e.id} entry={e} day={d.day} onDelete={onDelete} />
                ))}
              </ul>
            )}
            <div className="flex items-center gap-3 sm:justify-end">
              {d.minutes > 0 && <span className="t-body font-[560] tabular">{formatMinutes(d.minutes)}</span>}
              {onAdd && d.day <= today && (
                <Button variant="secondary" size="sm" onClick={() => onAdd(d.day)} aria-label={`Add hours on ${dayName(d.day)}`}>
                  <Plus aria-hidden className="size-4" />
                  Add hours
                </Button>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
