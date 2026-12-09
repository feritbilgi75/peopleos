import { useQuery } from "@tanstack/react-query";
import { essApi } from "@/services/hr/ess";
import { PageHeader } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { BankAccount } from "./BankAccount";
import { PersonalForm } from "./PersonalForm";
import { ProfileChange } from "./ProfileChange";
import { Facts, LinkButton, Section, TOUCH, day } from "./shared";

export function MyProfilePage() {
  const q = useQuery({ queryKey: ["ess", "me"], queryFn: essApi.me, retry: false });
  const p = q.data?.profile;
  return (
    <div className={`flex flex-col gap-6 ${TOUCH}`}>
      <PageHeader title="My profile" description="Update your contact details and emergency contact. A new name or work email needs HR approval; job and pay change only through HR." />
      {q.isPending && (
        <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading your profile">
          <Skeleton className="h-10 w-full max-w-xl" />
          <Skeleton className="h-10 w-full max-w-xl" />
          <Skeleton className="h-10 w-full max-w-xl" />
        </div>
      )}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {p && (
        <>
          <Section id="profile-personal" title="Contact details" description="You can change these yourself. HR and your manager see the new values at once." index={0}>
            <PersonalForm profile={p} />
          </Section>
          <Section id="profile-bank" title="Bank account" description="Payroll pays into this account. A change needs HR approval first." index={1}>
            <BankAccount holder={`${p.first_name} ${p.last_name}`} />
          </Section>
          <Section
            id="profile-hr"
            title="Managed by HR"
            description="A new name or work email goes to HR for approval. Job title and the rest of your record change only through HR."
            index={2}
            actions={<LinkButton to="/requests/new/general_request">Ask HR for a change</LinkButton>}
          >
            <Facts
              items={[
                { label: "Name", value: `${p.first_name} ${p.last_name}` },
                { label: "Work email", value: p.work_email },
                { label: "Job title", value: p.job_title },
                { label: "Department", value: p.department_name },
                { label: "Employee number", value: <span className="tabular">{p.employee_number}</span> },
                { label: "Started", value: day(p.hire_date) },
              ]}
            />
            <ProfileChange current={{ first_name: p.first_name, last_name: p.last_name, work_email: p.work_email }} />
          </Section>
        </>
      )}
    </div>
  );
}
