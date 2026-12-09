"""core_hr: audit and outbox event names (pure string constants). Skeleton: owner WP-0.

Names come from MODULE1_PLAN.md section 3. ``AuditService.record()`` takes a plain string,
so the platform enum does not change. ``access.denied`` and ``data.sensitive_read`` already
exist in the platform and are not repeated here.
"""

from __future__ import annotations

# 3.1 HRIS
EMPLOYEE_HIRED = "hr.employee.hired"
EMPLOYEE_UPDATED = "hr.employee.updated"  # changed field names only, never values
EMPLOYEE_TERMINATED = "hr.employee.terminated"
CONTRACT_CREATED = "hr.contract.created"
QUALIFICATION_ADDED = "hr.qualification.added"
QUALIFICATION_REMOVED = "hr.qualification.removed"
DOCUMENT_UPLOADED = "hr.document.uploaded"  # shared with 3.5
DOCUMENT_DOWNLOADED = "hr.document.downloaded"  # non-self reads only
DOCUMENT_DELETED = "hr.document.deleted"

# 3.2 Organisation
DEPARTMENT_CREATED = "hr.department.created"
DEPARTMENT_UPDATED = "hr.department.updated"
POSITION_CREATED = "hr.position.created"
POSITION_UPDATED = "hr.position.updated"
POSITION_ASSIGNED = "hr.position.assigned"
REPORTING_LINE_CHANGED = "hr.reporting_line.changed"

# 3.3 Time and attendance (clock-in and clock-out are not audited)
TIMESHEET_SUBMITTED = "hr.timesheet.submitted"
TIMESHEET_APPROVED = "hr.timesheet.approved"
TIMESHEET_REJECTED = "hr.timesheet.rejected"
ABSENCE_RECORDED = "hr.absence.recorded"
LEAVE_ADJUSTED = "hr.leave.adjusted"
LEAVE_ENTITLEMENT_RUN = "hr.leave.entitlement_run"
FLEX_REQUESTED = "hr.flex.requested"
FLEX_DECIDED = "hr.flex.decided"

# 3.4 Payroll and benefits (no amounts in any payload)
PAY_CHANGED = "hr.pay.changed"
BONUS_CREATED = "hr.bonus.created"
BONUS_DELETED = "hr.bonus.deleted"
DEDUCTION_CREATED = "hr.deduction.created"
DEDUCTION_DELETED = "hr.deduction.deleted"
BENEFIT_PLAN_CREATED = "hr.benefit_plan.created"
BENEFIT_PLAN_UPDATED = "hr.benefit_plan.updated"
BENEFIT_ENROLLED = "hr.benefit.enrolled"
PAYROLL_CALCULATED = "hr.payroll.calculated"
PAYROLL_APPROVED = "hr.payroll.approved"
PAYROLL_REPORT_EXPORTED = "hr.payroll.report_exported"

# 3.5 Employee self-service
PERSONAL_UPDATED = "hr.personal.updated"  # field names only
BANK_CHANGE_REQUESTED = "hr.bank_change.requested"
BANK_CHANGE_APPROVED = "hr.bank_change.approved"
BANK_CHANGE_REJECTED = "hr.bank_change.rejected"
# FR-ESS-009: name / work e-mail change. Details hold field names and the change id only.
PROFILE_CHANGE_REQUESTED = "hr.profile_change.requested"
PROFILE_CHANGE_APPROVED = "hr.profile_change.approved"
PROFILE_CHANGE_REJECTED = "hr.profile_change.rejected"

ALL_EVENTS: frozenset[str] = frozenset(
    value for name, value in globals().items() if name.isupper() and isinstance(value, str)
)
