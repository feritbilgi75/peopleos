import { Link } from "react-router";
import { ArrowRight, Lock } from "lucide-react";
import { useAuth } from "@/app/auth";
import { CompensationTab } from "@/features/directory/parts";
import { PayRecord } from "./PayRecord";
import type { TabContext } from "./types";

const linkClass = "inline-flex min-h-9 items-center gap-1.5 t-small font-[550] text-accent hover:underline";

/**
 * Pay, for people who can read payroll. The salary figures, the pay history, bonuses and deductions
 * appear only to people who hold `compensation:read:all` (the server checks it again, and asks
 * for `payroll:manage` on every write); everyone else gets the way to the
 * pay runs, where payslips live, and a plain sentence about why the figures are not here.
 */
export function PayTab({ id, file }: TabContext) {
  const { user, can } = useAuth();
  const isSelf = user?.employee_id === id;
  return (
    <div className="flex flex-col gap-6">
      {can("compensation:read:all") ? (
        <>
          <CompensationTab id={id} />
          <PayRecord id={id} name={`${file.first_name} ${file.last_name}`} canWrite={can("payroll:manage") && !isSelf} />
        </>
      ) : (
        <p className="flex gap-2 rounded-md bg-sunken px-3 py-2.5 t-small text-muted">
          <Lock aria-hidden className="mt-0.5 size-3.5 shrink-0" />
          Pay figures are shown to people with compensation access. Your role can open payroll, not individual salaries.
        </p>
      )}
      <div className="flex flex-col gap-1">
        <p className="t-small text-muted measure">
          Payslips for {file.first_name} come from the pay runs and reach the employee once a run is approved.
        </p>
        <ul className="flex flex-wrap gap-x-5 gap-y-1">
          <li>
            <Link to="/payroll" className={linkClass}>Open pay runs <ArrowRight aria-hidden className="size-3.5" /></Link>
          </li>
          <li>
            <Link to="/payroll/benefits" className={linkClass}>Benefit plans <ArrowRight aria-hidden className="size-3.5" /></Link>
          </li>
          {isSelf && can("ess:use") && (
            <li>
              <Link to="/me/payslips" className={linkClass}>My payslips <ArrowRight aria-hidden className="size-3.5" /></Link>
            </li>
          )}
        </ul>
      </div>
    </div>
  );
}
