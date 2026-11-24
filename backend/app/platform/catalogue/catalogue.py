"""Static catalogue of the four HRM modules defined in the assignment (PDF pp.1–2).

Status values are deliberately honest (FR-PLAT-005):
- ``implemented``: working code in this repository;
- ``awaiting_scope_confirmation``: (unused since RC-001 was resolved on 2026-11-24);
- ``architecture_only``: designed in docs/architecture, not implemented;
- ``synthetic_fixture``: read-only fictional data that supports the platform.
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


@dataclass(frozen=True)
class HrmModule:
    key: str
    number: int
    name: str
    purpose: str
    status: str
    features: tuple[Feature, ...]


A, B, S = "architecture_only", "implemented", "synthetic_fixture"  # B = built

CATALOGUE: tuple[HrmModule, ...] = (
    HrmModule(
        "core-hr",
        1,
        "Core HR & Workforce Administration",
        "Centralise employee information, organisational structures and administrative HR "
        "processes across the employee lifecycle.",
        A,
        (
            Feature(
                "hris",
                "Employee information (HRIS)",
                "§1.2.1",
                "Profiles, contracts, job history, qualifications, personnel records.",
                S,
            ),
            Feature(
                "org",
                "Organisation & positions",
                "§1.2.2",
                "Hierarchies, departments, positions, reporting lines, headcount.",
                S,
            ),
            Feature(
                "time",
                "Time, attendance & leave",
                "§1.2.3",
                "Working hours, absences, overtime, leave balances, flexible work.",
                S,
            ),
            Feature(
                "payroll",
                "Payroll & benefits",
                "§1.2.4",
                "Salaries, bonuses, deductions, benefits, statutory reporting.",
                S,
            ),
            Feature(
                "ess",
                "Employee self-service",
                "§1.2.5",
                "Web and mobile access to HR information and transactions.",
                A,
            ),
        ),
    ),
    HrmModule(
        "talent",
        2,
        "Talent Acquisition & Development",
        "Attract, recruit, develop, evaluate and retain talent in line with "
        "organisational objectives.",
        A,
        (
            Feature(
                "ats",
                "Recruitment & applicant tracking",
                "§2.2.1",
                "Requisitions, candidates, CV screening, interviews, pipelines.",
                A,
            ),
            Feature(
                "onboarding",
                "Onboarding & offboarding",
                "§2.2.2",
                "Entry and exit processes, documents, access management.",
                A,
            ),
            Feature(
                "performance",
                "Performance & goals",
                "§2.2.3",
                "KPIs, OKRs, appraisals, 360-degree feedback.",
                A,
            ),
            Feature(
                "learning",
                "Learning & development",
                "§2.2.4",
                "Training, competency assessments, certifications.",
                S,
            ),
            Feature(
                "succession",
                "Career & succession",
                "§2.2.5",
                "High-potential identification, career paths, successors.",
                A,
            ),
        ),
    ),
    HrmModule(
        "analytics",
        3,
        "People Analytics & Workforce Intelligence",
        "Turn HR data into insight and predictions for workforce planning and "
        "evidence-based decisions.",
        A,
        (
            Feature(
                "dashboard",
                "HR analytics dashboard",
                "§3.2.1",
                "Headcount, turnover, absenteeism, recruiting, labour cost.",
                A,
            ),
            Feature(
                "planning",
                "Workforce planning & forecasting",
                "§3.2.2",
                "Future staffing, capacity and personnel cost.",
                A,
            ),
            Feature(
                "attrition",
                "Retention & attrition prediction",
                "§3.2.3",
                "Turnover-risk models and retention actions.",
                A,
            ),
            Feature(
                "skills",
                "Skills & talent intelligence",
                "§3.2.4",
                "Competency analysis, skill gaps, role matching.",
                A,
            ),
            Feature(
                "scenarios",
                "Scenario analysis",
                "§3.2.5",
                "Simulate restructuring, hiring and compensation changes.",
                A,
            ),
        ),
    ),
    HrmModule(
        "experience",
        4,
        "AI-Powered HR Experience & Process Automation",
        "Improve employee experience and HR efficiency with assistants, automated "
        "workflows and AI-supported services.",
        B,
        (
            Feature(
                "copilot",
                "HR Copilot",
                "§4.2.1",
                "Answers about leave, pay, benefits and policies from your own record and the "
                "policy handbook, with cited sources.",
                B,
            ),
            Feature(
                "workflows",
                "Workflow automation",
                "§4.2.2",
                "Leave, document and onboarding requests with multi-step approvals, history, "
                "notifications and a request-type builder.",
                B,
            ),
            Feature(
                "decision-support",
                "Decision support",
                "§4.2.3",
                "Skill-gap analysis, training and role-match recommendations with a visible "
                "score breakdown and human review.",
                B,
            ),
            Feature(
                "engagement",
                "Experience & engagement",
                "§4.2.4",
                "Anonymous surveys with minimum group sizes, feedback inbox, recognition and "
                "sentiment estimates.",
                B,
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
        "Read-only fictional organisation supplied by the Core HR fixture adapter.",
        "implemented",
    ),
)
