import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { currentWeekKey, shiftWeek, weekLabel } from "./weeks";

export function WeekNav({ week, onChange }: { week: string; onChange: (w: string) => void }) {
  const thisWeek = currentWeekKey();
  return (
    <div className="flex items-center gap-1.5" role="group" aria-label="Week">
      <Button variant="secondary" size="sm" aria-label="Previous week" onClick={() => onChange(shiftWeek(week, -1))}>
        <ChevronLeft aria-hidden className="size-4" />
      </Button>
      <span className="min-w-[10.5rem] text-center t-body font-[560] tabular" aria-live="polite">{weekLabel(week)}</span>
      <Button variant="secondary" size="sm" aria-label="Next week" onClick={() => onChange(shiftWeek(week, 1))}>
        <ChevronRight aria-hidden className="size-4" />
      </Button>
      <Button variant="ghost" size="sm" disabled={week === thisWeek} onClick={() => onChange(thisWeek)}>This week</Button>
    </div>
  );
}
