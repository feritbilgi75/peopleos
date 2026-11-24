"""FICTIONAL reference data for Module 4 (Corvane Industries is not a real company).

Policy texts are invented for the demo and are not legal or HR advice. Loaded by
``app.seed``; tests use the same data so behaviour is checked against what demos show.
"""

from __future__ import annotations

from typing import Any

WORKFLOW_DEFINITIONS: list[dict[str, Any]] = [
    {
        "key": "leave_request",
        "name": "Leave request",
        "description": "Book annual, sick or personal leave. Your line manager approves it.",
        "category": "leave",
        "fields": [
            {
                "name": "leave_type",
                "label": "Type of leave",
                "type": "select",
                "options": ["annual", "sick", "personal"],
            },
            {"name": "start_date", "label": "First day", "type": "date"},
            {"name": "end_date", "label": "Last day", "type": "date"},
            {
                "name": "reason",
                "label": "Note for your manager",
                "type": "textarea",
                "required": False,
            },
        ],
        "steps": [{"name": "Line manager approval", "assignee": "manager"}],
    },
    {
        "key": "document_approval",
        "name": "Document approval",
        "description": "Ask for a contract change, certificate or policy exception.",
        "category": "document",
        "fields": [
            {"name": "document_title", "label": "Document", "type": "text"},
            {
                "name": "document_type",
                "label": "Kind of document",
                "type": "select",
                "options": [
                    "Contract amendment",
                    "Employment certificate",
                    "Policy exception",
                    "Other",
                ],
            },
            {"name": "details", "label": "What should change, and why", "type": "textarea"},
        ],
        "steps": [
            {"name": "Line manager approval", "assignee": "manager"},
            {"name": "People team review", "assignee": "hr"},
        ],
    },
    {
        "key": "onboarding",
        "name": "New starter onboarding",
        "description": "Prepare a new colleague's first day: approval, equipment and accounts.",
        "category": "onboarding",
        "fields": [
            {"name": "starter_name", "label": "New starter's name", "type": "text"},
            {"name": "start_date", "label": "First working day", "type": "date"},
            {"name": "role_title", "label": "Job title", "type": "text"},
            {
                "name": "equipment",
                "label": "Equipment",
                "type": "select",
                "options": ["Standard laptop", "Developer laptop", "No equipment"],
            },
            {"name": "notes", "label": "Anything else", "type": "textarea", "required": False},
        ],
        "steps": [{"name": "People team approval", "assignee": "hr"}],
        "fulfilment_group": "hr",
        "fulfilment_name": "Prepare first day",
    },
    {
        "key": "general_request",
        "name": "General HR request",
        "description": "Anything else for the People team.",
        "category": "general",
        "fields": [
            {"name": "subject", "label": "Subject", "type": "text"},
            {"name": "details", "label": "Details", "type": "textarea"},
        ],
        "steps": [{"name": "People team", "assignee": "hr"}],
    },
]

POLICIES: list[dict[str, str]] = [
    {
        "key": "annual-leave",
        "title": "Annual leave",
        "category": "leave",
        "visibility": "all",
        "summary": "How much annual leave you get, how to book it and what happens at year end.",
        "body": """# Annual leave
## Entitlement
Employees with less than five years of service receive 14 working days of annual leave per calendar year. From the fifth year of service the entitlement is 20 working days. Part-time employees receive leave in proportion to their contracted hours.
## Booking leave
Book leave through a Leave request in PeopleOS at least two weeks in advance for absences of three days or more. Your line manager approves or rejects the request. Approved days are deducted from your balance immediately.
## Carry-over
Up to 5 unused days can be carried over to the next year and must be used by 31 March. Days beyond that expire unless the People team agreed an exception in writing.
## Public holidays
Public holidays are not deducted from annual leave. Leave requests count working days from Monday to Friday only.""",
    },
    {
        "key": "sick-leave",
        "title": "Sick leave",
        "category": "leave",
        "visibility": "all",
        "summary": "Reporting sickness, medical certificates and paid sick days.",
        "body": """# Sick leave
## Reporting sickness
If you are unwell, tell your line manager before 10:00 on the first day of absence and record the absence as Sick leave in PeopleOS.
## Medical certificate
A medical certificate is required for sickness lasting more than three consecutive working days. Give it to the People team directly; managers never see medical details.
## Paid sick days
Employees receive 10 paid sick days per calendar year. Longer absences are handled individually with the People team.""",
    },
    {
        "key": "personal-leave",
        "title": "Personal and family leave",
        "category": "leave",
        "visibility": "all",
        "summary": "Personal days, bereavement, parental leave.",
        "body": """# Personal and family leave
## Personal days
Every employee has 3 personal days per year for moving house, family matters or appointments that cannot be scheduled outside working hours.
## Bereavement
Up to 5 paid days are granted after the death of a close family member. Request them as Personal leave; the People team will not ask for documentation.
## Parental leave
Birth parents receive 16 weeks of paid parental leave and other parents receive 4 weeks, which can be taken within the first year. Speak to the People team at least eight weeks before the planned start.""",
    },
    {
        "key": "payroll-calendar",
        "title": "Payroll calendar and payslips",
        "category": "payroll",
        "visibility": "all",
        "summary": "When salaries are paid, where to find payslips, how bonuses are paid.",
        "body": """# Payroll calendar and payslips
## Pay date
Salaries are paid monthly on the last working day of the month. If that day is a public holiday, pay arrives on the previous working day.
## Payslips
Payslips are e-mailed two working days before the pay date. Report any error to the Payroll team before the 5th of the following month.
## Bonus
Annual bonuses are paid with the March salary and depend on company results and your individual objectives. Your bonus target is shown as a percentage of your base salary.
## Expenses
Approved expense claims are reimbursed with the next monthly salary.""",
    },
    {
        "key": "benefits-overview",
        "title": "Benefits overview",
        "category": "benefits",
        "visibility": "all",
        "summary": "Health insurance, meal card, pension, wellbeing budget.",
        "body": """# Benefits overview
## Health insurance
All permanent employees are covered by private health insurance from their first day. Spouses and children can be added at the company's cost. Dental treatment is covered up to a yearly limit.
## Meal card
Full-time employees receive a meal card topped up on the first working day of each month.
## Pension
Corvane matches pension contributions up to 5 percent of base salary after three months of service.
## Wellbeing budget
Each employee has a yearly wellbeing budget for sports, gym membership or courses. Claim it through a General HR request with the receipt.""",
    },
    {
        "key": "remote-work",
        "title": "Remote and hybrid work",
        "category": "workplace",
        "visibility": "all",
        "summary": "Office days, working from home and working abroad.",
        "body": """# Remote and hybrid work
## Hybrid pattern
Teams agree their office days; the default is two office days per week. Fully remote arrangements need approval through a Document approval request.
## Home office
The company provides a laptop and a one-off home office allowance. Equipment remains company property.
## Working abroad
Working from another country for more than 10 working days per year needs prior approval from the People team because of tax and insurance rules.""",
    },
    {
        "key": "onboarding-guide",
        "title": "Onboarding guide",
        "category": "onboarding",
        "visibility": "all",
        "summary": "What happens before and during a new colleague's first week.",
        "body": """# Onboarding guide
## Before the first day
The hiring manager submits a New starter onboarding request at least ten working days before the start date. The People team approves it and prepares the contract, accounts and equipment.
## First day
New starters receive their laptop, building access and a buddy from their team. The first day starts at 09:30 with a welcome session.
## First month
Managers hold a check-in at the end of week one and week four. Mandatory trainings on security and the code of conduct must be completed within 30 days.""",
    },
    {
        "key": "code-of-conduct",
        "title": "Code of conduct",
        "category": "conduct",
        "visibility": "all",
        "summary": "Respect, confidentiality and how to raise concerns.",
        "body": """# Code of conduct
## Respect
We treat colleagues, customers and partners with respect. Harassment and discrimination are never tolerated.
## Confidentiality
Personal data about colleagues may only be used for the purpose it was collected for. Do not share salary or health information of others.
## Raising concerns
Concerns can be raised with your manager, the People team or anonymously through the engagement surveys. Retaliation against anyone raising a concern in good faith is a disciplinary offence.""",
    },
    {
        "key": "manager-approvals",
        "title": "Manager guide to approvals",
        "category": "management",
        "visibility": "managers",
        "summary": "How managers should handle leave and document requests.",
        "body": """# Manager guide to approvals
## Response time
Decide on requests within three working days. Requests still waiting after five working days are escalated to the People team.
## Leave decisions
Approve leave unless it would leave the team without cover for critical work. If you reject, give a reason and suggest alternative dates.
## Sickness
Never ask employees for medical details. Certificates go to the People team only.""",
    },
    {
        "key": "compensation-review",
        "title": "Compensation review guidelines",
        "category": "payroll",
        "visibility": "hr",
        "summary": "Pay bands and the yearly salary review process (People team only).",
        "body": """# Compensation review guidelines
## Pay bands
Each pay grade from E1 to E5 has a published band. Offers above the band midpoint need approval from the Head of People Operations.
## Yearly review
Salary reviews take place in February. Increases are proposed by managers within the budget and validated by the People team for consistency and equal pay.
## Confidentiality
Individual compensation data is visible only to the employee and the People team. Managers receive budget totals, not their reports' salaries.""",
    },
]

SKILLS: list[tuple[str, str, str]] = [
    ("python", "Python", "Engineering"),
    ("typescript", "TypeScript", "Engineering"),
    ("sql", "SQL and data modelling", "Engineering"),
    ("cloud", "Cloud infrastructure", "Engineering"),
    ("testing", "Test automation", "Engineering"),
    ("security", "Security engineering", "Engineering"),
    ("data_analysis", "Data analysis", "Analytics"),
    ("product_discovery", "Product discovery", "Product"),
    ("ux_research", "User research", "Product"),
    ("financial_modelling", "Financial modelling", "Finance"),
    ("payroll_compliance", "Payroll compliance", "Finance"),
    ("employment_law", "Employment practice", "People"),
    ("coaching", "Coaching", "Leadership"),
    ("leadership", "People leadership", "Leadership"),
    ("communication", "Communication", "Core"),
    ("stakeholder_management", "Stakeholder management", "Core"),
    ("customer_empathy", "Customer empathy", "Core"),
    ("negotiation", "Negotiation", "Core"),
]

COURSES: list[tuple[str, str, str, int, int]] = [
    ("py-201", "Python for production services", "python", 3, 16),
    ("py-301", "Advanced Python and performance", "python", 5, 24),
    ("ts-201", "TypeScript in practice", "typescript", 3, 12),
    ("sql-201", "Relational modelling and query tuning", "sql", 4, 14),
    ("cloud-201", "Cloud foundations", "cloud", 3, 16),
    ("cloud-301", "Operating services at scale", "cloud", 5, 24),
    ("test-201", "Testing strategies", "testing", 4, 10),
    ("sec-201", "Secure coding", "security", 3, 8),
    ("sec-301", "Threat modelling and incident response", "security", 5, 20),
    ("data-201", "Analytics with SQL and notebooks", "data_analysis", 4, 14),
    ("prd-201", "Product discovery workshop", "product_discovery", 4, 12),
    ("ux-201", "Interviewing users", "ux_research", 3, 8),
    ("fin-201", "Financial modelling basics", "financial_modelling", 3, 12),
    ("pay-201", "Payroll and statutory reporting", "payroll_compliance", 4, 10),
    ("law-201", "Employment practice essentials", "employment_law", 3, 10),
    ("lead-101", "First-time manager programme", "leadership", 3, 24),
    ("lead-301", "Leading leaders", "leadership", 5, 30),
    ("coach-201", "Coaching conversations", "coaching", 4, 8),
    ("comm-201", "Clear written communication", "communication", 4, 6),
    ("stake-201", "Working with stakeholders", "stakeholder_management", 4, 8),
    ("cx-201", "Customer conversations", "customer_empathy", 4, 6),
    ("neg-201", "Negotiation fundamentals", "negotiation", 3, 8),
]

DEPARTMENT_SKILLS: dict[str, list[str]] = {
    "ENG": ["python", "typescript", "sql", "cloud", "testing", "security", "communication"],
    "PRD": [
        "product_discovery",
        "ux_research",
        "data_analysis",
        "communication",
        "stakeholder_management",
    ],
    "PPL": [
        "employment_law",
        "coaching",
        "communication",
        "stakeholder_management",
        "data_analysis",
    ],
    "FIN": ["financial_modelling", "payroll_compliance", "data_analysis", "sql", "communication"],
    "OPS": ["data_analysis", "stakeholder_management", "communication", "negotiation"],
    "SAL": ["negotiation", "customer_empathy", "communication", "stakeholder_management"],
    "SUP": ["customer_empathy", "communication", "testing", "data_analysis"],
    "ITS": ["security", "cloud", "python", "communication"],
}

ROLE_REQUIREMENTS: list[dict[str, Any]] = [
    {
        "key": "senior_software_engineer",
        "title": "Senior software engineer",
        "description": "Designs and operates backend services; mentors other engineers.",
        "skills": [
            {"skill_key": "python", "level": 4, "weight": 5},
            {"skill_key": "sql", "level": 4, "weight": 3},
            {"skill_key": "cloud", "level": 3, "weight": 3},
            {"skill_key": "testing", "level": 4, "weight": 3},
            {"skill_key": "communication", "level": 3, "weight": 2},
        ],
    },
    {
        "key": "engineering_manager",
        "title": "Engineering manager",
        "description": "Leads an engineering team of five to ten people.",
        "skills": [
            {"skill_key": "leadership", "level": 4, "weight": 5},
            {"skill_key": "coaching", "level": 4, "weight": 4},
            {"skill_key": "communication", "level": 4, "weight": 3},
            {"skill_key": "stakeholder_management", "level": 3, "weight": 3},
            {"skill_key": "python", "level": 3, "weight": 2},
        ],
    },
    {
        "key": "security_analyst",
        "title": "Security analyst",
        "description": "Monitors, investigates and hardens company systems.",
        "skills": [
            {"skill_key": "security", "level": 4, "weight": 5},
            {"skill_key": "cloud", "level": 3, "weight": 3},
            {"skill_key": "python", "level": 2, "weight": 2},
            {"skill_key": "communication", "level": 3, "weight": 2},
        ],
    },
    {
        "key": "hr_business_partner",
        "title": "HR business partner",
        "description": "Advises managers on people matters for a group of departments.",
        "skills": [
            {"skill_key": "employment_law", "level": 4, "weight": 4},
            {"skill_key": "coaching", "level": 3, "weight": 3},
            {"skill_key": "stakeholder_management", "level": 4, "weight": 4},
            {"skill_key": "data_analysis", "level": 2, "weight": 2},
        ],
    },
    {
        "key": "customer_success_lead",
        "title": "Customer success lead",
        "description": "Owns relationships with key customers and leads a small team.",
        "skills": [
            {"skill_key": "customer_empathy", "level": 4, "weight": 5},
            {"skill_key": "negotiation", "level": 3, "weight": 3},
            {"skill_key": "communication", "level": 4, "weight": 3},
            {"skill_key": "leadership", "level": 3, "weight": 2},
        ],
    },
]

SURVEY_TEXT_POOL: list[str] = [
    "Clear priorities this quarter, thanks to the new planning rhythm.",
    "Too many meetings, I hardly have focus time.",
    "My manager is supportive and gives useful feedback.",
    "The office is noisy and it is difficult to concentrate.",
    "Onboarding of new colleagues felt smooth and welcoming.",
    "Workload is not balanced across the team, some of us are overworked.",
    "I appreciate the flexible hybrid pattern.",
    "Decisions are sometimes delayed and unclear.",
    "Great collaboration with the product team lately.",
    "More training budget would help.",
    "Not enough recognition for support work.",
    "Happy with the benefits, the health insurance is excellent.",
]
