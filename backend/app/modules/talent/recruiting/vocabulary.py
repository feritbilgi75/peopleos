"""Module 2 recruitment: default CV synonyms for the demo skills.

Used when ``ta_skill.keywords`` is empty. A synonym is a whole word or phrase that counts as a
match for the skill (for example "postgres" for SQL). Job-related terms only.
"""

from __future__ import annotations

DEFAULT_SYNONYMS: dict[str, list[str]] = {
    "python": ["python", "django", "fastapi", "pandas"],
    "typescript": ["typescript", "javascript", "react", "node.js"],
    "sql": ["sql", "postgres", "postgresql", "data modelling", "data modeling"],
    "cloud": ["cloud", "aws", "azure", "gcp", "kubernetes", "terraform"],
    "testing": ["test automation", "pytest", "unit tests", "integration tests", "qa"],
    "security": ["security", "owasp", "threat modelling", "penetration testing"],
    "data_analysis": ["data analysis", "analytics", "dashboards", "statistics"],
    "product_discovery": ["product discovery", "roadmap", "user interviews"],
    "ux_research": ["user research", "usability testing", "ux research"],
    "financial_modelling": [
        "financial modelling",
        "financial modeling",
        "forecasting",
        "budgeting",
    ],
    "payroll_compliance": ["payroll", "payroll compliance", "statutory reporting"],
    "employment_law": ["employment law", "labour law", "labor law", "hr policy"],
    "coaching": ["coaching", "mentoring", "mentor"],
    "leadership": ["leadership", "people management", "team lead", "line management"],
    "communication": ["communication", "presenting", "writing", "facilitation"],
    "stakeholder_management": ["stakeholder management", "stakeholders", "cross-functional"],
    "customer_empathy": ["customer empathy", "customer success", "customer support"],
    "negotiation": ["negotiation", "negotiating", "contracts", "deal closing"],
}
