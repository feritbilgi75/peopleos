import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/app/auth";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Dialog } from "@/components/ui/Dialog";
import { Segmented, TextAreaField } from "@/components/ui/Fields";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { useToast } from "@/components/ui/Toast";
import { careerApi, type CareerApplication, type CareerOpening } from "@/services/talent/career";
import { CareerLinks, FormMessage, KEY, StagePill, errorText, formatDate } from "./shared";

type View = "openings" | "mine";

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

/** /careers/openings: roles open to employees, and your own applications. */
export function OpeningsPage() {
  const { can } = useAuth();
  const [view, setView] = useState<View>("openings");
  const mine = useQuery({ queryKey: [...KEY, "applications"], queryFn: careerApi.applications });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Internal openings" description="Roles that teams opened to employees. Apply for one and follow it here." />
      <CareerLinks current="openings" can={can} />
      <Segmented
        label="Opening views"
        value={view}
        onChange={setView}
        options={[
          { value: "openings", label: "Open roles" },
          { value: "mine", label: "My applications", count: mine.data?.length },
        ]}
      />
      {view === "openings" ? <Openings /> : <MyApplications onBrowse={() => setView("openings")} />}
    </div>
  );
}
