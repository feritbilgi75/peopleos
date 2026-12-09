import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmDialog, Dialog } from "@/components/ui/Dialog";
import { Segmented, TextAreaField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill, type Tone } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { request, type Schemas } from "@/services/api";
import { CAREER_BASE, careerApi, type CareerApplication, type CareerOpening } from "@/services/talent/career";
import { CareerLinks, FormMessage, KEY, StagePill, errorText, formatDate } from "./shared";

type View = "openings" | "mine" | "moves";
type CareerMove = Schemas["CareerMoveView"];

/** HR: internal hires and applying one to the Module 1 employee record (FR-TALENT-205). */
const moveData = {
  list: () => request<CareerMove[]>("GET", `${CAREER_BASE}/internal/moves`),
  apply: (applicationId: number) => request<CareerMove>("POST", `${CAREER_BASE}/internal/moves/${applicationId}/apply`),
};

function ApplyDialog({ opening, onClose }: { opening: CareerOpening; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [note, setNote] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const apply = useMutation({
    mutationFn: () => careerApi.apply(opening.id, note.trim()),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      toast({ tone: "success", title: "Application sent", body: `You applied for ${opening.title}. HR and the hiring manager can see it.` });
      onClose();
    },
    onError: (e) => setMessage(errorText(e)),
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`Apply for ${opening.title}`}
      description="Your own manager is told only when your application reaches the interview stage."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={apply.isPending} onClick={() => apply.mutate()}>Send application</Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <p className="t-body text-muted">
          {opening.department_name}, hiring manager {opening.hiring_manager_name}. You meet {opening.skills_met} of {opening.skills_total} listed skills.
        </p>
        <TextAreaField label="A short note (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={4} hint="Say why this move fits you. Up to 1,000 characters." />
        {message && <FormMessage>{message}</FormMessage>}
      </div>
    </Dialog>
  );
}

function FitText({ o }: { o: CareerOpening }) {
  if (o.skills_total === 0) return <span className="text-muted">No skills listed</span>;
  return (
    <div className="min-w-0">
      <p className="tabular">{o.skills_met} of {o.skills_total} skills met</p>
      <p className="t-small text-muted">
        {o.skills.map((s) => `${s.skill_name} ${s.my_level ?? "none"} of ${s.min_level}`).join(" · ")}
      </p>
    </div>
  );
}

function Openings() {
  const [applying, setApplying] = useState<CareerOpening | null>(null);
  const openings = useQuery({ queryKey: [...KEY, "openings"], queryFn: careerApi.openings });
  if (openings.isError) return <ErrorState error={openings.error} onRetry={() => void openings.refetch()} />;
  if (openings.data?.length === 0) {
    return <EmptyState title="No internal openings right now">When a team opens a role to employees, it shows up here with how your skills fit.</EmptyState>;
  }
  const columns: Column<CareerOpening>[] = [
    {
      key: "title",
      header: "Role",
      cell: (o) => (
        <div className="min-w-0">
          <p className="font-[550]">{o.title}</p>
          <p className="t-small text-muted">{o.department_name} · hiring manager {o.hiring_manager_name}</p>
        </div>
      ),
    },
    { key: "fit", header: "Your skill fit", hideOnMobile: true, cell: (o) => <FitText o={o} /> },
    { key: "opened", header: "Opened", hideOnMobile: true, cell: (o) => <span className="tabular">{formatDate(o.opened_at)}</span> },
    {
      key: "action",
      header: "",
      className: "text-right",
      cell: (o) =>
        o.my_application_stage ? (
          <StagePill stage={o.my_application_stage} />
        ) : o.can_apply ? (
          <Button size="sm" aria-label={`Apply for ${o.title}`} onClick={() => setApplying(o)}>Apply</Button>
        ) : (
          <StatusPill tone="neutral">{o.blocked_reason ?? "Not open to you"}</StatusPill>
        ),
    },
  ];
  return (
    <div className="enter flex flex-col gap-3">
      <DataTable caption="Internal openings" columns={columns} rows={openings.data} rowKey={(o) => o.id} loading={openings.isPending} />
      <p className="t-small text-muted measure">Your own manager is told only when your application reaches the interview stage. HR and the hiring manager see it from the start.</p>
      {applying && <ApplyDialog key={applying.id} opening={applying} onClose={() => setApplying(null)} />}
    </div>
  );
}

function MyApplications({ onBrowse }: { onBrowse: () => void }) {
  const rows = useQuery({ queryKey: [...KEY, "applications"], queryFn: careerApi.applications });
  if (rows.isError) return <ErrorState error={rows.error} onRetry={() => void rows.refetch()} />;
  if (rows.isPending) return <Skeleton className="h-40 w-full" />;
  if (rows.data.length === 0) {
    return (
      <EmptyState title="You have not applied for anything yet" action={<Button variant="secondary" onClick={onBrowse}>See the openings</Button>}>
        Applications you send show up here with their current stage.
      </EmptyState>
    );
  }
  const columns: Column<CareerApplication>[] = [
    {
      key: "title",
      header: "Role",
      cell: (a) => (
        <div className="min-w-0">
          <p className="font-[550]">{a.title}</p>
          <p className="t-small text-muted">{a.department_name}</p>
        </div>
      ),
    },
    { key: "stage", header: "Stage", cell: (a) => <StagePill stage={a.stage} /> },
    { key: "applied", header: "Applied", hideOnMobile: true, cell: (a) => <span className="tabular">{formatDate(a.applied_at)}</span> },
    { key: "updated", header: "Last change", hideOnMobile: true, cell: (a) => <span className="tabular">{formatDate(a.updated_at)}</span> },
  ];
  return (
    <div className="enter flex flex-col gap-3">
      <DataTable caption="My applications" columns={columns} rows={rows.data} rowKey={(a) => a.id} />
      <p className="t-small text-muted measure">HR moves an application from stage to stage. You get a notification each time.</p>
    </div>
  );
}

const MOVE_STATUS: Record<string, { label: string; tone: Tone }> = {
  waiting: { label: "Starts later", tone: "neutral" },
  due: { label: "Ready to apply", tone: "warning" },
  applied: { label: "In the employee record", tone: "success" },
};
const CHANGE_TEXT: Record<string, string> = {
  promotion: "promotion",
  title_change: "new job title",
  transfer: "new department",
  manager_change: "new manager",
};

/** Internal hires and whether HR has written them to the Module 1 employee record. */
function InternalHires() {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirming, setConfirming] = useState<CareerMove | null>(null);
  const rows = useQuery({ queryKey: [...KEY, "moves"], queryFn: moveData.list });
  const apply = useMutation({
    mutationFn: (m: CareerMove) => moveData.apply(m.application_id),
    onSuccess: (m) => {
      void qc.invalidateQueries({ queryKey: KEY });
      void qc.invalidateQueries({ queryKey: ["hris"] });
      const what = m.change_types.map((t) => CHANGE_TEXT[t] ?? t).join(", ");
      toast({ tone: "success", title: "Employee record updated", body: `${m.employee_name}: ${what || "nothing to change"}.` });
      setConfirming(null);
    },
    onError: (e) => {
      setConfirming(null);
      toast({ tone: "error", title: "Could not update the employee record", body: errorText(e) });
    },
  });
  if (rows.isError) return <ErrorState error={rows.error} onRetry={() => void rows.refetch()} />;
  if (rows.isPending) return <Skeleton className="h-40 w-full" />;
  if (rows.data.length === 0) {
    return <EmptyState title="No internal hires yet">When a hiring manager hires an employee through an internal opening, the move shows up here for HR.</EmptyState>;
  }
  const columns: Column<CareerMove>[] = [
    {
      key: "person",
      header: "Person",
      cell: (m) => (
        <div className="min-w-0">
          <p className="font-[550]">{m.employee_name}</p>
          <p className="t-small text-muted">{m.from_job_title || "Earlier role"} → {m.to_job_title}, {m.to_department_name}</p>
        </div>
      ),
    },
    { key: "kind", header: "Move", hideOnMobile: true, cell: (m) => (m.kind === "promotion" ? "Promotion" : "Lateral move") },
    { key: "start", header: "Starts", hideOnMobile: true, cell: (m) => <span className="tabular">{formatDate(m.effective_date)}</span> },
    {
      key: "status",
      header: "Status",
      cell: (m) => {
        const s = MOVE_STATUS[m.status] ?? { label: m.status, tone: "neutral" as Tone };
        return <StatusPill tone={s.tone}>{s.label}</StatusPill>;
      },
    },
    {
      key: "action",
      header: "",
      className: "text-right",
      cell: (m) =>
        m.can_apply ? (
          <Button size="sm" aria-label={`Apply the move of ${m.employee_name}`} onClick={() => setConfirming(m)}>Apply to record</Button>
        ) : null,
    },
  ];
  return (
    <div className="enter flex flex-col gap-3">
      <DataTable caption="Internal hires" columns={columns} rows={rows.data} rowKey={(m) => m.application_id} />
      <p className="t-small text-muted measure">
        A hire decision does not change the employee record by itself. On or after the start date, HR applies it: the job title, department and manager change and the job history gets a row for each, dated on the start date. Each move is applied once. Nobody applies their own move.
      </p>
      <ConfirmDialog
        open={confirming !== null}
        onOpenChange={(o) => !o && setConfirming(null)}
        title="Apply this move to the employee record?"
        busy={apply.isPending}
        confirmLabel="Apply to record"
        onConfirm={() => confirming && apply.mutate(confirming)}
        body={
          confirming && (
            <p>
              {confirming.employee_name} becomes {confirming.to_job_title} in {confirming.to_department_name} from {formatDate(confirming.effective_date)}. The job history keeps the change, and the move cannot be applied a second time.
            </p>
          )
        }
      />
    </div>
  );
}

/** /careers/openings: roles open to employees, and your own applications. HR also applies internal hires here. */
export function OpeningsPage() {
  const { can } = useAuth();
  const hr = can("career:manage");
  const [view, setView] = useState<View>("openings");
  const mine = useQuery({ queryKey: [...KEY, "applications"], queryFn: careerApi.applications });
  const options: { value: View; label: string; count?: number }[] = [
    { value: "openings", label: "Open roles" },
    { value: "mine", label: "My applications", count: mine.data?.length },
  ];
  if (hr) options.push({ value: "moves", label: "Internal hires" });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Internal openings" description="Roles that teams opened to employees. Apply for one and follow it here." />
      <CareerLinks current="openings" can={can} />
      <Segmented label="Opening views" value={view} onChange={setView} options={options} />
      {view === "openings" ? <Openings /> : view === "moves" && hr ? <InternalHires /> : <MyApplications onBrowse={() => setView("openings")} />}
    </div>
  );
}
