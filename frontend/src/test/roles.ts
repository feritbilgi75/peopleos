import type { Permission } from "@/app/auth";

/**
 * The permissions of each demo role, copied from backend/app/platform/identity/permissions.py
 * (ROLE_PERMISSIONS). Used by the menu and overview tests to ask "what does this role see?".
 * If a role's permissions change in the backend, change them here and the tests will say
 * which menu entries move.
 */
const WORKFORCE: Permission[] = [
  "directory:read", "experience:use", "time:record", "ess:use", "recruit:interview", "lifecycle:read",
  "lifecycle:task", "performance:use", "learning:use", "career:use",
];
const HR: Permission[] = [
  ...WORKFORCE, "employee:read:all", "compensation:read:all", "workflow:approve", "workflow:read:all", "policy:manage",
  "talent:recommend", "engagement:report", "engagement:manage", "employee:write", "document:manage", "org:read",
  "headcount:read", "time:approve", "time:manage", "payroll:read", "payroll:manage", "recruit:read",
  "recruit:requisition:create", "recruit:manage", "lifecycle:manage", "performance:manage", "learning:team",
  "learning:manage", "career:team", "career:manage", "analytics:read:all", "analytics:cost:read", "analytics:plan",
];

export const ROLE_PERMISSIONS = {
  employee: WORKFORCE,
  manager: [
    ...WORKFORCE, "employee:read:team", "workflow:approve", "talent:recommend", "engagement:report", "org:read",
    "headcount:read", "time:approve", "recruit:read", "recruit:requisition:create", "recruit:decide",
    "performance:review:team", "learning:team", "career:team", "analytics:read:team",
  ],
  hr_specialist: HR,
  hr_admin: [
    ...HR, "workflow:admin", "talent:configure", "employee:terminate", "org:manage", "payroll:approve", "payroll:report",
    "recruit:decide", "attrition:read", "attrition:model:manage",
  ],
  system_admin: ["system:metrics:read"],
  auditor: ["audit:read"],
} as const satisfies Record<string, Permission[]>;

export type RoleName = keyof typeof ROLE_PERMISSIONS;
export const permissionsOf = (role: RoleName): Permission[] => [...ROLE_PERMISSIONS[role]];
