import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "@/services/api";
import { essApi, type EssMe } from "@/services/hr/ess";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { AlertList, LeaveRows, OpenRequests, ShortcutBar, WeekBlock } from "./MyHrParts";
import { CONTRACT_TYPE, EMPLOYMENT_TYPE, Facts, Section, TOUCH, day, stagger } from "./shared";

function Loading() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true" aria-label="Loading My HR">
      <Skeleton className="h-10 w-full" />
      <Skeleton className="h-28 w-full" />
      <Skeleton className="h-28 w-full" />
      <Skeleton className="h-20 w-full" />
    </div>
  );
}

function Notifications() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notifications"], queryFn: api.notifications });
  const read = useMutation({
    mutationFn: () => api.markRead(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const unread = (q.data?.items ?? []).filter((n) => !n.read).slice(0, 5);
  if (q.isPending || q.isError || unread.length === 0) return null;
  return (
    <Section
      id="me-notifications"
      title="Notifications"
      index={1}
      actions={
        <Button variant="ghost" size="sm" className="min-h-[44px] sm:min-h-8" loading={read.isPending} onClick={() => read.mutate()}>
          Mark all as read
        </Button>
      }
    >
      <ul className="flex flex-col divide-y divide-line rounded-md border border-line bg-surface">
        {unread.map((n, i) => (
          <li key={n.id} className="enter px-4 py-3" style={stagger(i)}>
            {n.link ? <Link to={n.link} className="inline-flex items-center t-body font-[560] hover:text-accent">{n.title}</Link> : <p className="t-body font-[560]">{n.title}</p>}
            <p className="t-small text-muted">{n.body}</p>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Summary({ me }: { me: EssMe }) {
  const { profile: p, contract: c, week } = me;
  return (
    <>
      {me.alerts.length > 0 && (
        <Section id="me-alerts" title="Needs your attention" description="Dates coming up and answers you are waiting for." index={0}>
          <AlertList alerts={me.alerts} />
        </Section>
      )}
      <Notifications />
      <Section id="me-job" title="Your job and contract" index={2}>
        <Facts
          items={[
            { label: "Job title", value: p.job_title },
            { label: "Department", value: p.department_name },
            { label: "Line manager", value: p.manager ? `${p.manager.name}, ${p.manager.job_title}` : "No line manager" },
            { label: "Location", value: p.location },
            { label: "Employee number", value: <span className="tabular">{p.employee_number}</span> },
            { label: "Started", value: day(p.hire_date) },
            { label: "Employment", value: EMPLOYMENT_TYPE[p.employment_type] ?? p.employment_type },
            {
              label: "Contract",
              value: c
                ? `${CONTRACT_TYPE[c.contract_type] ?? c.contract_type}, ${Number(c.weekly_hours)} h a week${c.end_date ? `, ends ${day(c.end_date)}` : ""}`
                : "No active contract on file",
            },
          ]}
        />
        <Link to="/me/documents" className="inline-flex min-h-[44px] w-fit items-center t-small font-[550] text-accent hover:underline sm:min-h-9">
          My documents and qualifications
        </Link>
      </Section>
      <Section id="me-contact" title="Contact details" description="HR and your manager see these." index={3}>
        <Facts
          items={[
            { label: "Work email", value: p.work_email },
            { label: "Mobile phone", value: <span className="tabular">{p.phone}</span> },
            { label: "Home city", value: p.home_city },
            {
              label: "Emergency contact",
              value: p.emergency_contact_name ? `${p.emergency_contact_name}${p.emergency_contact_phone ? `, ${p.emergency_contact_phone}` : ""}` : "Not set",
            },
          ]}
        />
        <Link to="/me/profile" className="inline-flex min-h-[44px] w-fit items-center t-small font-[550] text-accent hover:underline sm:min-h-9">
          Update my details or bank account
        </Link>
      </Section>
      <Section id="me-leave" title="Leave balances" description={`Days left for ${me.leave_balances[0]?.year ?? new Date().getFullYear()}.`} index={4}>
        <LeaveRows balances={me.leave_balances} />
      </Section>
      <Section id="me-week" title="This week" index={5}>
        <WeekBlock week={week} />
      </Section>
      <Section id="me-payslip" title="Latest payslip" index={6}>
        {me.latest_payslip ? (
          <div className="flex flex-col gap-1">
            <p className="t-body">
              <span className="font-[560]">{me.latest_payslip.period}</span>
              <span className="tabular">, take-home {Number(me.latest_payslip.net).toLocaleString("en-GB", { style: "currency", currency: "TRY" })}</span>
            </p>
            <p className="t-small text-muted measure">{me.data_notice}</p>
            <Link to="/me/payslips" className="inline-flex min-h-[44px] w-fit items-center t-small font-[550] text-accent hover:underline sm:min-h-9">
              Open my payslips
            </Link>
          </div>
        ) : (
          <p className="t-body text-muted">No approved payslip yet. A payslip appears here after HR approves the payroll run.</p>
        )}
      </Section>
      <Section id="me-open" title="Open requests" description="Things you sent that someone still has to answer." index={7}>
        <OpenRequests items={me.open_items} />
        <Link to="/requests" className="inline-flex min-h-[44px] w-fit items-center t-small font-[550] text-accent hover:underline sm:min-h-9">
          All my requests
        </Link>
      </Section>
    </>
  );
}

export function MyHrPage() {
  const q = useQuery({ queryKey: ["ess", "me"], queryFn: essApi.me, retry: false });
  const me = q.data;
  return (
    <div className={`flex flex-col gap-6 ${TOUCH}`}>
      <PageHeader
        title="My HR"
        description={me ? `${me.profile.first_name} ${me.profile.last_name}: your job, leave, hours and payslip in one place.` : "Your job, leave, hours and payslip in one place."}
      />
      {me && (
        <div className="enter">
          <ShortcutBar shortcuts={me.shortcuts} week={me.week} />
        </div>
      )}
      {q.isPending && <Loading />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {me && <Summary me={me} />}
    </div>
  );
}
