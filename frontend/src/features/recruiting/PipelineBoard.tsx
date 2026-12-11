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

type Props = {
  onMove: (m: MoveRequest) => void;
  busyId: number | null;
  hidePeople: boolean;
};

function Card({ a, stage, onMove, busyId }: { a: ApplicationSummary; stage: string } & Pick<Props, "onMove" | "busyId">) {
  const steps = a.allowed_moves.filter((s) => s !== "rejected" && s !== "withdrawn");
  const canReject = a.allowed_moves.includes("rejected");
  const canWithdraw = a.allowed_moves.includes("withdrawn");
  return (
    <li className="enter rounded-md border border-line bg-surface p-3">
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
            Screening match {a.latest_score.toFixed(1)} of 100<span className="text-muted">, </span>
            <Link to={`/recruiting/applications/${a.id}`} className="whitespace-nowrap text-accent underline underline-offset-2">see why</Link>
          </>
        )}
      </p>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        {stage === "offer" ? <StatusPill tone="warning">Decision pending</StatusPill> : <span />}
        {a.allowed_moves.length > 0 && (
          <MenuRoot>
            <MenuTrigger asChild>
              <Button variant="secondary" size="sm" aria-label={`Move ${a.applicant_name}`} loading={busyId === a.id}>
                <ArrowRightLeft aria-hidden className="size-4" />
                Move
              </Button>
            </MenuTrigger>
            <MenuContent>
              {steps.map((s) => (
                <MenuItem key={s} onSelect={() => onMove({ application: a, stage: s as Stage })}>
                  Move to {STAGE[s]?.label.toLowerCase() ?? s}
                </MenuItem>
              ))}
              {steps.length > 0 && (canReject || canWithdraw) && <MenuSeparator />}
              {canReject && <MenuItem danger onSelect={() => onMove({ application: a, stage: "rejected" })}>Reject…</MenuItem>}
              {canWithdraw && <MenuItem onSelect={() => onMove({ application: a, stage: "withdrawn" })}>Mark as withdrawn…</MenuItem>}
            </MenuContent>
          </MenuRoot>
        )}
      </div>
    </li>
  );
}

function Columns({ cols, label, ...rest }: { cols: PipelineColumn[]; label: string } & Props) {
  return (
    <div
      className="-mx-4 grid snap-x auto-cols-[minmax(220px,1fr)] grid-flow-col gap-3 overflow-x-auto px-4 pb-2 sm:mx-0 sm:px-0"
      role="group"
      aria-label={label}
    >
      {cols.map((c) => (
        <section
          key={c.stage}
          aria-label={`${STAGE[c.stage]?.label ?? c.stage}, ${c.count} ${c.count === 1 ? "application" : "applications"}`}
          className="enter flex min-w-0 snap-start flex-col gap-2 rounded-md border border-line bg-sunken/60 p-2"
        >
          <header className="flex items-center justify-between px-1 py-1">
            <h3 className="t-body font-[600]">{STAGE[c.stage]?.label ?? c.stage}</h3>
            <span className="t-small tabular text-muted">{c.count}</span>
          </header>
          {c.applications.length === 0 ? (
            <p className="px-1 pb-2 t-small text-muted">{c.count > 0 && rest.hidePeople ? "Hidden from you." : "No one here."}</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {c.applications.map((a) => (
                <Card key={a.id} a={a} stage={c.stage} onMove={rest.onMove} busyId={rest.busyId} />
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}

/**
 * The pipeline as one column per stage. There is no drag and drop: every card has a Move
 * menu that works with the keyboard, and the server lists the only moves that are allowed.
 * A score shows its number and says where the reasons are; it never decides a stage.
 * Rejected and withdrawn applications sit in a collapsed section below the active stages.
 */
export function PipelineBoard({ columns, ...rest }: { columns: PipelineColumn[] } & Props) {
  const active = columns.filter((c) => c.stage !== "rejected" && c.stage !== "withdrawn");
  const ended = columns.filter((c) => c.stage === "rejected" || c.stage === "withdrawn");
  const endedText = ended.map((c) => `${c.count} ${STAGE[c.stage]?.label.toLowerCase() ?? c.stage}`).join(", ");
  return (
    <div className="flex flex-col gap-3">
      {rest.hidePeople && columns.some((c) => c.count > 0) && (
        <p className="t-small text-muted measure">You see the counts only. The candidates are visible to the hiring manager and to HR.</p>
      )}
      <Columns cols={active} label="Pipeline stages" {...rest} />
      {ended.length > 0 && (
      <details className="rounded-md border border-line bg-surface px-3 py-2">
        <summary className="cursor-pointer t-body font-[520]">Ended applications ({endedText})</summary>
        <div className="mt-3">
          <Columns cols={ended} label="Ended stages" {...rest} />
        </div>
      </details>
      )}
    </div>
  );
}
