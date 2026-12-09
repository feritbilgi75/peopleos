import type { Permission } from "@/app/auth";

/**
 * "What you can do": one plain sentence per permission, grouped the way the menu is, with the
 * page that permission opens. The overview lists only the permissions the signed-in role holds,
 * so a role never reads about something it cannot do. The server checks every request anyway.
 */
export interface Access {
  permission: Permission;
  text: string;
  /** Where the permission leads, when there is one page for it. */
  to?: string;
}
export interface AccessArea { label: string; items: Access[] }

export const ACCESS: AccessArea[] = [
  {
    label: "Workspace",
    items: [
      { permission: "directory:read", text: "Look up colleagues in the people directory", to: "/directory" },
      { permission: "employee:read:team", text: "See full profiles and leave of the people who report to you", to: "/team" },
      { permission: "employee:read:all", text: "See full employee profiles across the company", to: "/directory" },
      { permission: "compensation:read:all", text: "View compensation records (each view is audited)" },
    ],
  },
  {
    label: "Core HR",
    items: [
      { permission: "ess:use", text: "See your own HR file, documents and payslips, and update your details", to: "/me" },
      { permission: "time:record", text: "Record your hours and ask for flexible work", to: "/time" },
      { permission: "time:approve", text: "Decide timesheets and flexible work requests for your team", to: "/time/team" },
      { permission: "time:manage", text: "Record absences and adjust leave entitlements", to: "/hr/absences" },
      { permission: "employee:write", text: "Hire people and edit employee files, contracts and qualifications", to: "/people/new" },
      { permission: "employee:write", text: "Decide name and work email changes that employees ask for", to: "/hr/profile-changes" },
      { permission: "employee:terminate", text: "Record that an employee has left the company" },
      { permission: "document:manage", text: "Manage the documents in any employee file" },
      { permission: "org:read", text: "Open the list of positions", to: "/org/positions" },
      { permission: "org:manage", text: "Change departments, positions and reporting lines", to: "/org" },
      { permission: "headcount:read", text: "See headcount by department and position", to: "/org/headcount" },
      { permission: "payroll:read", text: "Read pay runs, payslips and benefit plans", to: "/payroll" },
      { permission: "payroll:manage", text: "Run payroll, manage benefits and decide bank detail changes", to: "/hr/bank-changes" },
      { permission: "payroll:approve", text: "Approve a calculated pay run (a second person must approve it)" },
      { permission: "payroll:report", text: "Produce the statutory payroll report" },
    ],
  },
  {
    label: "Talent",
    items: [
      { permission: "recruit:read", text: "See job requisitions, candidates and the hiring pipeline", to: "/recruiting" },
      { permission: "recruit:requisition:create", text: "Open a job requisition", to: "/recruiting/requisitions/new" },
      { permission: "recruit:manage", text: "Manage candidates and move applications through the pipeline", to: "/recruiting/candidates" },
      { permission: "recruit:interview", text: "Give feedback on interviews you sit on the panel for", to: "/recruiting/interviews" },
      { permission: "recruit:decide", text: "Make the hiring decision for your requisitions" },
      { permission: "lifecycle:read", text: "Follow the onboarding and offboarding cases you are part of", to: "/lifecycle" },
      { permission: "lifecycle:task", text: "Complete your onboarding and offboarding tasks", to: "/lifecycle/tasks" },
      { permission: "lifecycle:manage", text: "Start cases and maintain the onboarding and offboarding checklists", to: "/admin/checklists" },
      { permission: "performance:use", text: "Set your goals, give feedback and read your reviews", to: "/performance" },
      { permission: "performance:review:team", text: "Review the goals and performance of your team", to: "/performance/team" },
      { permission: "performance:manage", text: "Run review cycles and release their results", to: "/admin/review-cycles" },
      { permission: "learning:use", text: "Browse and join courses, and keep track of your certifications", to: "/learning" },
      { permission: "learning:team", text: "See the learning and skill gaps of your team", to: "/learning/team" },
      { permission: "learning:manage", text: "Maintain the course catalogue and the training programs", to: "/admin/courses" },
      { permission: "career:use", text: "Explore career paths and apply for internal openings", to: "/careers" },
      { permission: "career:team", text: "Nominate and review high-potential people in your team", to: "/careers/potential" },
      { permission: "career:manage", text: "Maintain succession plans for critical positions", to: "/careers/succession" },
    ],
  },
  {
    label: "People analytics",
    items: [
      { permission: "analytics:read:team", text: "Read workforce indicators and skills for your team", to: "/analytics" },
      { permission: "analytics:read:all", text: "Read company-wide indicators, forecasts, attrition and skills", to: "/analytics" },
      { permission: "analytics:cost:read", text: "See numbers derived from pay, such as labour cost and scenarios" },
      { permission: "analytics:plan", text: "Save forecasts and scenarios and set skill targets" },
      { permission: "attrition:read", text: "Open individual attrition scores (each view is recorded)", to: "/analytics/attrition" },
      { permission: "attrition:model:manage", text: "Train and activate attrition models", to: "/analytics/attrition/models" },
    ],
  },
  {
    label: "HR services",
    items: [
      { permission: "experience:use", text: "Ask HR questions, send requests, answer surveys and recognise colleagues", to: "/copilot" },
      { permission: "workflow:approve", text: "Decide requests assigned to you or your team", to: "/approvals" },
      { permission: "workflow:read:all", text: "See every request in the company" },
      { permission: "workflow:admin", text: "Design request types and their approval routes", to: "/admin/request-types" },
      { permission: "policy:manage", text: "Publish new versions of policies" },
      { permission: "talent:recommend", text: "Use skill matching and review recommendations", to: "/talent" },
      { permission: "talent:configure", text: "Maintain the role profiles used for skill matching" },
      { permission: "engagement:report", text: "See survey results above the anonymity threshold" },
      { permission: "engagement:manage", text: "Create surveys and read the anonymous feedback inbox" },
    ],
  },
  {
    label: "Administration",
    items: [
      { permission: "audit:read", text: "Read and verify the security audit log", to: "/audit" },
      { permission: "system:metrics:read", text: "Monitor system health and request metrics", to: "/system" },
    ],
  },
];

/** The areas and items a role holds; areas with nothing left are dropped. */
export function accessFor(permissions: readonly string[]): AccessArea[] {
  const held = new Set(permissions);
  return ACCESS.map((a) => ({ ...a, items: a.items.filter((i) => held.has(i.permission)) })).filter((a) => a.items.length > 0);
}
