"""Static catalogue of the four HRM modules defined in the assignment (PDF pp.1–2).

Status values are deliberately honest (FR-PLAT-005). All four modules are built. Every listed
feature has working, tested code in this repository, so its status is ``implemented``, except
where only part of what the PDF names is built: that is ``partial`` and carries a short
``note`` saying what is missing (see docs/requirements/REQUIREMENTS.md). No feature is
``partial`` today: the feature rows follow the parent rows of REQUIREMENTS.md, whose remaining
limits (for example FR-TIME-009 and FR-ESS-008) are written there. A feature that is cut
later must be marked here again, for example ``architecture_only`` (designed in
docs/architecture, not built). Data is fictional.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Feature:
    key: str
    name: str
    pdf_ref: str
    summary: str
    status: str
    note: str = ""


@dataclass(frozen=True)
class HrmModule:
    key: str
    number: int
    name: str
    purpose: str
    status: str
    features: tuple[Feature, ...]


IMPLEMENTED = "implemented"
PARTIAL = "partial"

CATALOGUE: tuple[HrmModule, ...] = (
    HrmModule(
        "core-hr",
        1,
        "Core HR & Workforce Administration",
        "Centralise employee information, organisational structures and administrative HR "
        "processes across the employee lifecycle.",
        IMPLEMENTED,
        (
            Feature(
                "hris",
                "Employee information (HRIS)",
                "§1.2.1",
                "Profiles, contracts, job history, qualifications, personnel records.",
                IMPLEMENTED,
            ),
            Feature(
                "org",
                "Organisation & positions",
                "§1.2.2",
                "Hierarchies, departments, positions, reporting lines, headcount.",
                IMPLEMENTED,
            ),
            Feature(
                "time",
                "Time, attendance & leave",
                "§1.2.3",
                "Working hours, absences, overtime, leave balances, flexible work.",
                IMPLEMENTED,
            ),
            Feature(
                "payroll",
                "Payroll & benefits",
                "§1.2.4",
                "Salaries, bonuses, deductions, benefits, statutory reporting.",
                IMPLEMENTED,
            ),
            Feature(
                "ess",
                "Employee self-service",
                "§1.2.5",
                "Web and mobile access to HR information and transactions.",
                IMPLEMENTED,
            ),
        ),
    ),
    HrmModule(
        "talent",
        2,
        "Talent Acquisition & Development",
        "Attract, recruit, develop, evaluate and retain talent in line with "
        "organisational objectives.",
        IMPLEMENTED,
        (
            Feature(
                "ats",
                "Recruitment & applicant tracking",
                "§2.2.1",
                "Requisitions, candidates, CV screening, interviews, pipelines.",
                IMPLEMENTED,
            ),
            Feature(
                "onboarding",
                "Onboarding & offboarding",
                "§2.2.2",
                "Entry and exit processes, documents, access management.",
                IMPLEMENTED,
            ),
            Feature(
                "performance",
                "Performance & goals",
                "§2.2.3",
                "KPIs, OKRs, appraisals, 360-degree feedback.",
                IMPLEMENTED,
            ),
            Feature(
                "learning",
                "Learning & development",
                "§2.2.4",
                "Training, competency assessments, certifications.",
                IMPLEMENTED,
            ),
            Feature(
                "succession",
                "Career & succession",
                "§2.2.5",
                "High-potential identification, career paths, successors.",
                IMPLEMENTED,
            ),
        ),
    ),
    HrmModule(
        "analytics",
        3,
        "People Analytics & Workforce Intelligence",
        "Turn HR data into insight and predictions for workforce planning and "
        "evidence-based decisions.",
        IMPLEMENTED,
        (
            Feature(
                "dashboard",
                "HR analytics dashboard",
                "§3.2.1",
                "Headcount, turnover, absenteeism, recruiting, labour cost.",
                IMPLEMENTED,
            ),
            Feature(
                "planning",
                "Workforce planning & forecasting",
                "§3.2.2",
                "Future staffing, capacity and personnel cost.",
                IMPLEMENTED,
            ),
            Feature(
                "attrition",
                "Retention & attrition prediction",
                "§3.2.3",
                "Turnover-risk models and retention actions.",
                IMPLEMENTED,
            ),
            Feature(
                "skills",
                "Skills & talent intelligence",
                "§3.2.4",
                "Competency analysis, skill gaps, role matching.",
                IMPLEMENTED,
            ),
            Feature(
                "scenarios",
                "Scenario analysis",
                "§3.2.5",
                "Simulate restructuring, hiring and compensation changes.",
                IMPLEMENTED,
            ),
        ),
    ),
    HrmModule(
        "experience",
        4,
        "AI-Powered HR Experience & Process Automation",
        "Improve employee experience and HR efficiency with assistants, automated "
        "workflows and AI-supported services.",
        IMPLEMENTED,
        (
            Feature(
                "copilot",
                "HR Copilot",
                "§4.2.1",
                "Answers about leave, pay, benefits and policies from your own record and the "
                "policy handbook, with cited sources.",
                IMPLEMENTED,
            ),
            Feature(
                "workflows",
                "Workflow automation",
                "§4.2.2",
                "Leave, document and onboarding requests with multi-step approvals, history, "
                "notifications and a request-type builder. Steps can go to the line manager, the "
                "People team, HR administrators or a department's queue. Requesters can attach "
                ".txt or .csv documents; fixed rules suggest a kind and key values that an approver "
                "confirms (suggested, not verified).",
                IMPLEMENTED,
            ),
            Feature(
                "decision-support",
                "Decision support",
                "§4.2.3",
                "Skill-gap analysis, training and role-match recommendations, a hiring shortlist "
                "for an open requisition and team allocation suggestions, each with a visible "
                "reason and human review.",
                IMPLEMENTED,
            ),
            Feature(
                "engagement",
                "Experience & engagement",
                "§4.2.4",
                "Anonymous surveys with minimum group sizes, feedback inbox, recognition and "
                "sentiment estimates.",
                IMPLEMENTED,
            ),
        ),
    ),
)

PLATFORM_FEATURES: tuple[Feature, ...] = (
    Feature(
        "identity",
        "Sign-in, sessions and roles",
        "p.3 Implementation",
        "Adapted from the Project #1 login design.",
        "implemented",
    ),
    Feature(
        "audit",
        "Tamper-evident audit log",
        "p.3 Architecture (security)",
        "Hash-chained security events with verification.",
        "implemented",
    ),
    Feature(
        "directory",
        "Employee directory",
        "—",
        "Search and profiles of the fictional organisation, served by Module 1 (Core HR).",
        "implemented",
    ),
)
