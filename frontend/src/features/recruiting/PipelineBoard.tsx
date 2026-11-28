import { Link } from "react-router";
import { ArrowRightLeft } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { MenuContent, MenuItem, MenuRoot, MenuSeparator, MenuTrigger } from "@/components/ui/Menu";
import { StatusPill } from "@/components/ui/StatusPill";
import type { ApplicationSummary, PipelineColumn, Stage } from "@/services/talent/recruiting";
import { STAGE, formatDate } from "./shared";

export interface MoveRequest {
  application: ApplicationSummary;
  stage: Stage;
}

/**
 * The pipeline as one column per stage. There is no drag and drop: every card has a Move
 * menu that works with the keyboard, and the server lists the only moves that are allowed.
 * A score shows its number and says where the reasons are; it never decides a stage.
 */
export function PipelineBoard({
  columns,
  onMove,
  busyId,
  hidePeople,
}: {
  columns: PipelineColumn[];
  onMove: (m: MoveRequest) => void;
  busyId: number | null;
  /** The viewer sees counts only (a manager looking at a report's requisition). */
  hidePeople: boolean;
}) {
  return (
    <div className="flex flex-col gap-3">
      {hidePeople && columns.some((c) => c.count > 0) && (
        <p className="t-small text-muted measure">
          You see the counts only. The candidates are visible to the hiring manager and to HR.
        </p>
      )}
      <div
        className="-mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 sm:mx-0 sm:px-0"
        role="group"
        aria-label="Pipeline stages"
      >
        {columns.map((c) => (
          <section
            key={c.stage}
            aria-label={`${STAGE[c.stage]?.label ?? c.stage}, ${c.count} ${c.count === 1 ? "application" : "applications"}`}
            className="enter flex w-[252px] shrink-0 snap-start flex-col gap-2 rounded-md border border-line bg-sunken/60 p-2"
          >
            <header className="flex items-center justify-between px-1 py-1">
              <h3 className="t-body font-[600]">{STAGE[c.stage]?.label ?? c.stage}</h3>
              <span className="t-small tabular text-muted">{c.count}</span>
            </header>
            {c.applications.length === 0 ? (
              <p className="px-1 pb-2 t-small text-muted">{c.count > 0 && hidePeople ? "Hidden from you." : "No one here."}</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {c.applications.map((a) => (
                  <li key={a.id} className="enter rounded-md border border-line bg-surface p-3">
                    <Link to={`/recruiting/applications/${a.id}`} className="t-body font-[560] text-accent hover:underline">
                      {a.applicant_name}
                    </Link>
                    <p className="t-small text-muted">
                      Applied {formatDate(a.applied_at)}
                      {a.interviews > 0 && `, ${a.interviews} ${a.interviews === 1 ? "interview" : "interviews"}`}
                    </p>
                    <p className="mt-1 t-small tabular">
                      {a.latest_score === null ? (
                        <span className="text-muted">Not screened</span>
                      ) : (
                        <>
                          Screening match {a.latest_score.toFixed(1)} of 100
                          <span className="text-muted">, </span>
                          <Link to={`/recruiting/applications/${a.id}`} className="text-accent hover:underline">see why</Link>
                        </>
                      )}
                    </p>
                    <div className="mt-2 flex items-center justify-between gap-2">
                      {c.stage === "offer" ? <StatusPill tone="warning">Decision pending</StatusPill> : <span />}
                      {a.allowed_moves.length > 0 && (
                        <MenuRoot>
                          <MenuTrigger asChild>
                            <Button variant="secondary" size="sm" aria-label={`Move ${a.applicant_name}`} loading={busyId === a.id}>
                              <ArrowRightLeft aria-hidden className="size-4" />
                              Move
                            </Button>
                          </MenuTrigger>
                          <MenuContent>
                            {a.allowed_moves.filter((s) => s !== "rejected" && s !== "withdrawn").map((s) => (
                              <MenuItem key={s} onSelect={() => onMove({ application: a, stage: s as Stage })}>
                                Move to {STAGE[s]?.label.toLowerCase() ?? s}
                              </MenuItem>
                            ))}
                            {a.allowed_moves.some((s) => s === "rejected" || s === "withdrawn") && a.allowed_moves.length > 2 && <MenuSeparator />}
                            {a.allowed_moves.includes("rejected") && (
                              <MenuItem danger onSelect={() => onMove({ application: a, stage: "rejected" })}>Reject…</MenuItem>
                            )}
                            {a.allowed_moves.includes("withdrawn") && (
                              <MenuItem onSelect={() => onMove({ application: a, stage: "withdrawn" })}>Mark as withdrawn…</MenuItem>
                            )}
                          </MenuContent>
                        </MenuRoot>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))}
      </div>
    </div>
  );
}
