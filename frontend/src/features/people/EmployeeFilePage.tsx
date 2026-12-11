import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import * as Tabs from "@radix-ui/react-tabs";
import { ArrowLeft, LogOut } from "lucide-react";
import { useAuth } from "@/app/auth";
import { hrisApi } from "@/services/hr/hris";
import { PageHeader } from "@/components/ui/Page";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";
import { TERMINATION_REASON, day, label } from "./format";
import { ContractsTab } from "./tabs/ContractsTab";
import { DocumentsTab } from "./tabs/DocumentsTab";
import { JobTab } from "./tabs/JobTab";
import { PayTab } from "./tabs/PayTab";
import { ProfileTab } from "./tabs/ProfileTab";
import { QualificationsTab } from "./tabs/QualificationsTab";
import type { TabContext } from "./tabs/types";
import { SignInPanel } from "./SignInPanel";

const tabClass =
  "h-9 shrink-0 border-b-2 border-transparent px-0 sm:px-1 t-small font-[550] text-muted hover:text-ink data-[state=active]:border-accent data-[state=active]:text-ink";

function EmployeeFileView({ id }: { id: number }) {
  const { user, can } = useAuth();
  const [params, setParams] = useSearchParams();
  const q = useQuery({ queryKey: ["hris", id, "file"], queryFn: () => hrisApi.getFile(id), retry: false });

  const back = (
    <Link to="/directory" className="inline-flex w-fit items-center gap-1.5 t-small text-muted hover:text-ink">
      <ArrowLeft aria-hidden className="size-3.5" /> Directory
    </Link>
  );
  if (q.isPending) return <div className="flex flex-col gap-6">{back}<Skeleton className="h-10 w-72" /><Skeleton className="h-64 w-full" /></div>;
  if (q.isError) return <div className="flex flex-col gap-6">{back}<ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;

  const file = q.data;
  const isSelf = user?.employee_id === id;
  const isHr = can("employee:read:all");
  const active = file.status === "active";
  const ctx: TabContext = {
    id,
    file,
    canEdit: can("employee:write") && !isSelf && active,
    canTerminate: can("employee:terminate") && !isSelf && active,
    canManageDocuments: can("document:manage"),
    isHr,
  };
  // Contracts and documents are private to the person and HR. Hiding the tab is a courtesy; the server decides.
  const sensitive = isSelf || isHr;
  const tabs = [
    { value: "profile", name: "Profile", body: <ProfileTab {...ctx} /> },
    { value: "job", name: "Job", body: <JobTab {...ctx} /> },
    ...(sensitive ? [{ value: "contracts", name: "Contracts", body: <ContractsTab {...ctx} /> }] : []),
    { value: "qualifications", name: "Qualifications", body: <QualificationsTab {...ctx} /> },
    ...(sensitive ? [{ value: "documents", name: "Documents", body: <DocumentsTab {...ctx} /> }] : []),
    // Pay is for people who can read payroll; the salary figures inside need compensation access on top.
    ...(can("payroll:read") ? [{ value: "pay", name: "Pay", body: <PayTab {...ctx} /> }] : []),
  ];
  const wanted = params.get("tab");
  const tab = tabs.some((t) => t.value === wanted) ? (wanted as string) : "profile";
  const select = (value: string) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("tab", value);
      return next;
    }, { replace: true });

  return (
    <div className="flex flex-col gap-6">
      {back}
      <PageHeader
        title={`${file.first_name} ${file.last_name}`}
        description={`${file.job_title}, ${file.department_name}`}
        actions={<StatusPill tone={active ? "success" : "neutral"}>{active ? "Active" : "Left the company"}</StatusPill>}
      />
      {!active && (
        <p className="enter flex gap-2 rounded-md bg-sunken px-3 py-2.5 t-small text-muted">
          <LogOut aria-hidden className="mt-0.5 size-3.5 shrink-0" />
          <span>
            Left the company{file.termination_date ? ` on ${day(file.termination_date)}` : ""}.
            {file.termination_reason && ` Reason: ${label(TERMINATION_REASON, file.termination_reason).toLowerCase()}${file.termination_type ? `, ${file.termination_type}` : ""}.`}
          </span>
        </p>
      )}
      {can("employee:terminate") && !isSelf && <SignInPanel employeeId={id} employed={active} />}
      <Tabs.Root value={tab} onValueChange={select}>
        <Tabs.List aria-label="Employee file" className="mb-5 flex gap-4 overflow-x-auto sm:gap-5 border-b border-line">
          {tabs.map((t) => (
            <Tabs.Trigger key={t.value} value={t.value} className={tabClass}>{t.name}</Tabs.Trigger>
          ))}
        </Tabs.List>
        {tabs.map((t) => (
          <Tabs.Content key={t.value} value={t.value} className="enter">{t.body}</Tabs.Content>
        ))}
      </Tabs.Root>
    </div>
  );
}

/** /people/:id. The id is checked here so a bad address gets an explanation, not a failed request. */
export function EmployeeFilePage() {
  const { id } = useParams();
  const n = Number(id);
  if (!/^\d+$/.test(id ?? "") || !Number.isSafeInteger(n) || n < 1) {
    return (
      <div className="flex flex-col gap-6">
        <PageHeader title="Employee file" />
        <EmptyState title="This address is not an employee file">
          Employee files are opened from the people directory. Go back and choose a person from the list.
        </EmptyState>
      </div>
    );
  }
  return <EmployeeFileView id={n} />;
}
