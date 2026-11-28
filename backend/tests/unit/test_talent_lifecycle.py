"""Module 2 onboarding and offboarding: pure rules (MODULE2_PLAN.md section 3.2).

No database and no HTTP. These tests pin the checklist rules, the status moves, the closing
blockers, the progress text and the resource policy.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.modules.talent.lifecycle import checklist as rules
from app.modules.talent.lifecycle import policy
from app.platform.identity.permissions import Principal, Role

START = date(2026, 12, 7)
HEADS = {10: 501, 11: None}


def item(
    title: str = "Do the thing",
    category: str = "task",
    owner: str = "hr",
    dept: int | None = None,
    offset: int = 0,
    system: str | None = None,
    doc: str | None = None,
) -> rules.ItemSpec:
    return rules.ItemSpec(title, category, owner, dept, offset, system, doc)


def plan(kind: str, items: list[rules.ItemSpec], **kw: object) -> rules.CasePlan:
    args: dict[str, object] = {
        "person_id": 7,
        "manager_id": 8,
        "head_of": lambda d: HEADS.get(d) if d is not None else None,
    }
    args.update(kw)
    return rules.plan_case(kind, items, START, **args)  # type: ignore[arg-type]


def principal(role: Role, employee_id: int | None = 7, user_id: int = 70) -> Principal:
    return Principal(
        user_id=user_id,
        email="x@corvane.example",
        display_name="X",
        role=role,
        employee_id=employee_id,
        session_id=1,
    )


# --- assignee and due date ---------------------------------------------------------------


def test_assignee_resolution_by_owner_kind() -> None:
    def who(kind: str, dept: int | None = None) -> rules.Assignee:
        return rules.resolve_assignee(
            kind, person_id=7, manager_id=8, department_head_id=HEADS.get(dept) if dept else None
        )

    assert who("hr") == rules.Assignee(None, "hr")
    assert who("manager") == rules.Assignee(8, None)
    assert who("self") == rules.Assignee(7, None)
    assert who("department", 10) == rules.Assignee(501, None)


def test_missing_department_head_falls_back_to_hr() -> None:
    hr = rules.Assignee(None, "hr")
    assert (
        rules.resolve_assignee("department", person_id=7, manager_id=8, department_head_id=None)
        == hr
    )
    assert (
        rules.resolve_assignee("manager", person_id=7, manager_id=None, department_head_id=1) == hr
    )
    assert rules.resolve_assignee("self", person_id=None, manager_id=8, department_head_id=1) == hr
    result = plan("onboarding", [item(owner="department", dept=11)])
    assert result.tasks[0].assignee == hr


def test_due_date_from_offset() -> None:
    assert rules.due_date(START, 0) == START
    assert rules.due_date(START, -3) == date(2026, 12, 4)
    assert rules.due_date(START, 30) == date(2027, 1, 6)
    result = plan(
        "onboarding", [item(offset=-7), item(category="document", doc="id_copy", offset=2)]
    )
    assert result.tasks[0].due_date == date(2026, 11, 30)
    assert result.documents[0].due_date == date(2026, 12, 9)


def test_offboarding_generates_revoke_task_per_active_grant() -> None:
    template = [item("Revoke e-mail", "access_revoke", system="email")]
    result = plan(
        "offboarding",
        template,
        active_systems=["email", "vpn", "code_repo"],
        system_names={"vpn": "VPN", "code_repo": "Code repository"},
        system_owner=lambda key: 10 if key == "vpn" else None,
    )
    systems = [t.system_key for t in result.tasks]
    assert systems == ["email", "vpn", "code_repo"]  # the template item is not repeated
    assert all(t.category == "access_revoke" for t in result.tasks)
    assert result.revoke_systems == ["email", "vpn", "code_repo"]
    vpn = next(t for t in result.tasks if t.system_key == "vpn")
    assert vpn.title == "Revoke access to VPN" and vpn.assignee.employee_id == 501
    assert next(t for t in result.tasks if t.system_key == "code_repo").assignee.role == "hr"
    assert all(t.due_date == START for t in result.tasks[1:])


def test_joiners_get_grant_tasks_and_no_extra_revoke_tasks() -> None:
    result = plan(
        "onboarding",
        [
            item("Mail", "access_grant", system="email"),
            item("Mail again", "access_grant", system="email"),
        ],
        active_systems=["vpn"],
    )
    assert result.grant_systems == ["email"] and len(result.tasks) == 1
    assert result.revoke_systems == []


# --- template validation -----------------------------------------------------------------


def test_template_with_zero_items_is_refused() -> None:
    with pytest.raises(rules.ChecklistRuleError) as err:
        rules.validate_items("onboarding", [])
    assert err.value.code == "no_items"


@pytest.mark.parametrize(
    ("kind", "bad", "code"),
    [
        ("onboarding", item(title="  "), "invalid_title"),
        ("onboarding", item(category="bogus"), "invalid_category"),
        ("onboarding", item(owner="boss"), "invalid_owner"),
        ("onboarding", item(owner="department"), "owner_department"),
        ("onboarding", item(offset=366), "invalid_offset"),
        ("onboarding", item(offset=-91), "invalid_offset"),
        ("onboarding", item(category="access_grant"), "system_required"),
        ("onboarding", item(category="document", doc="selfie"), "document_type_required"),
        ("onboarding", item(category="access_revoke", system="vpn"), "category_not_for_kind"),
        ("offboarding", item(category="access_grant", system="vpn"), "category_not_for_kind"),
    ],
)
def test_template_item_rules(kind: str, bad: rules.ItemSpec, code: str) -> None:
    with pytest.raises(rules.ChecklistRuleError) as err:
        rules.validate_items(kind, [item(), bad])
    assert err.value.code == code and err.value.field == "items[1]"


def test_a_valid_template_passes_and_has_a_cap() -> None:
    rules.validate_items("offboarding", [item(), item("Revoke", "access_revoke", system="vpn")])
    with pytest.raises(rules.ChecklistRuleError) as err:
        rules.validate_items("onboarding", [item()] * (rules.MAX_ITEMS + 1))
    assert err.value.code == "too_many_items"


def test_department_template_wins_over_the_general_one() -> None:
    both = [(1, None), (2, 10)]
    assert rules.pick_template(both, 10) == 2
    assert rules.pick_template(both, 11) == 1
    assert rules.pick_template([(2, 10)], 11) is None
    assert rules.pick_template([], 10) is None


# --- task status -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new"),
    [("open", "done"), ("open", "blocked"), ("blocked", "open"), ("blocked", "done")],
)
def test_allowed_task_moves(old: str, new: str) -> None:
    rules.check_task_move(old, new, is_hr=False, category="task", note="Waiting for a laptop")


@pytest.mark.parametrize(
    ("old", "new", "code"),
    [
        ("done", "open", "task_closed"),
        ("skipped", "done", "task_closed"),
        ("open", "open", "no_change"),
        ("open", "weird", "invalid_status"),
    ],
)
def test_refused_task_moves(old: str, new: str, code: str) -> None:
    with pytest.raises(rules.ChecklistRuleError) as err:
        rules.check_task_move(old, new, is_hr=True, category="task", note="x")
    assert err.value.code == code


def test_skipping_is_hr_only_and_needs_a_reason() -> None:
    with pytest.raises(rules.ChecklistRuleError) as err:
        rules.check_task_move("open", "skipped", is_hr=False, category="task", note="not needed")
    assert err.value.code == "skip_hr_only"
    with pytest.raises(rules.ChecklistRuleError) as err:
        rules.check_task_move("open", "skipped", is_hr=True, category="task", note=" ")
    assert err.value.code == "note_required"
    rules.check_task_move("open", "skipped", is_hr=True, category="task", note="Remote worker")


def test_blocking_needs_a_note_and_access_tasks_need_evidence() -> None:
    with pytest.raises(rules.ChecklistRuleError) as err:
        rules.check_task_move("open", "blocked", is_hr=False, category="task", note="")
    assert err.value.code == "note_required"
    for category in ("access_grant", "access_revoke"):
        with pytest.raises(rules.ChecklistRuleError) as err:
            rules.check_task_move("open", "done", is_hr=True, category=category, note="ok")
        assert err.value.code == "evidence_required"
        rules.check_task_move(
            "open", "done", is_hr=True, category=category, note="Ticket 123 closed"
        )
    rules.check_task_move("open", "done", is_hr=False, category="task", note="")


def test_overdue_only_for_open_work_past_its_date() -> None:
    today = date(2026, 12, 10)
    assert rules.is_overdue("open", date(2026, 12, 9), today)
    assert rules.is_overdue("blocked", date(2026, 12, 1), today)
    assert not rules.is_overdue("open", today, today)
    assert not rules.is_overdue("done", date(2026, 12, 1), today)
    assert not rules.is_overdue("skipped", date(2026, 12, 1), today)


# --- closing and progress ----------------------------------------------------------------


def blockers(kind: str = "offboarding", **kw: object) -> tuple[str, str] | None:
    args: dict[str, object] = {
        "open_tasks": 0,
        "unresolved_documents": 0,
        "active_systems": [],
        "effective": date(2026, 12, 1),
        "today": date(2026, 12, 7),
    }
    args.update(kw)
    return rules.close_blockers(kind, **args)  # type: ignore[arg-type]


def test_close_blockers_in_order() -> None:
    assert blockers() is None
    assert blockers(active_systems=["vpn"], open_tasks=3)[0] == "access_still_active"  # type: ignore[index]
    assert blockers(open_tasks=2)[0] == "tasks_open"  # type: ignore[index]
    assert blockers(unresolved_documents=1)[0] == "documents_open"  # type: ignore[index]
    assert blockers(effective=date(2026, 12, 8))[0] == "exit_date_not_reached"  # type: ignore[index]


def test_joiner_close_ignores_access_and_dates() -> None:
    assert blockers("onboarding", active_systems=["vpn"], effective=date(2026, 12, 30)) is None


def test_progress_counts_tasks_and_documents() -> None:
    done, total = rules.progress(
        ["done", "open", "skipped", "blocked"], ["verified", "missing", "waived", "received"]
    )
    assert (done, total) == (4, 8)
    assert rules.progress_text(done, total) == "4 of 8 done"
    assert rules.progress_text(0, 0) == "No items yet"


def test_names_and_work_email() -> None:
    assert rules.split_name("Nora Brandt") == ("Nora", "Brandt")
    assert rules.split_name("Anna Maria Lopez") == ("Anna Maria", "Lopez")
    assert rules.split_name("Cher") == ("Cher", "Cher")
    assert rules.work_email("Elif", "Karaca") == "elif.karaca@corvane.example"
    assert rules.work_email("Elif", "Karaca", 1) == "elif.karaca2@corvane.example"
    assert rules.work_email("Şule", "Yıldız") == "sule.yildiz@corvane.example"
    assert rules.work_email("", "") == "new.starter@corvane.example"


# --- resource policy ---------------------------------------------------------------------


def test_hr_sees_every_case() -> None:
    for role in (Role.HR_SPECIALIST, Role.HR_ADMIN):
        p = principal(role, 1)
        for status in ("draft", "pending_approval", "active", "completed"):
            level = policy.view_level(
                p,
                status=status,
                employee_id=9,
                case_manager_id=3,
                team=frozenset(),
                holds_task=False,
            )
            assert level == policy.FULL


def test_manager_sees_team_and_own_hire_only() -> None:
    boss = principal(Role.MANAGER, 3)
    kw = {"status": "pending_approval", "holds_task": False}
    assert (
        policy.view_level(boss, employee_id=9, case_manager_id=None, team=frozenset({9}), **kw)
        == policy.FULL
    )
    assert (
        policy.view_level(boss, employee_id=None, case_manager_id=3, team=frozenset(), **kw)
        == policy.FULL
    )
    assert (
        policy.view_level(boss, employee_id=9, case_manager_id=4, team=frozenset({10}), **kw)
        is None
    )


def test_person_sees_own_case_only_once_it_is_active() -> None:
    me = principal(Role.EMPLOYEE, 9)
    for status, expected in (
        ("draft", None),
        ("pending_approval", None),
        ("rejected", None),
        ("cancelled", None),
        ("active", policy.FULL),
        ("completed", policy.FULL),
    ):
        got = policy.view_level(
            me, status=status, employee_id=9, case_manager_id=3, team=frozenset(), holds_task=False
        )
        assert got == expected, status
    other = policy.view_level(
        me, status="active", employee_id=10, case_manager_id=3, team=frozenset(), holds_task=False
    )
    assert other is None


def test_task_holder_sees_own_tasks_in_an_active_case() -> None:
    it = principal(Role.EMPLOYEE, 20)
    kw = {"employee_id": 9, "case_manager_id": 3, "team": frozenset(), "holds_task": True}
    assert policy.view_level(it, status="active", **kw) == policy.OWN_TASKS
    assert policy.view_level(it, status="completed", **kw) == policy.OWN_TASKS
    assert policy.view_level(it, status="pending_approval", **kw) is None


def test_task_update_rule() -> None:
    hr = principal(Role.HR_SPECIALIST, 1)
    me = principal(Role.EMPLOYEE, 20)
    assert policy.deny_task_update(hr, 20, None) is None
    assert policy.deny_task_update(hr, None, "hr") is None
    assert policy.deny_task_update(me, 20, None) is None
    assert policy.deny_task_update(me, 21, None) == "not_assignee"
    assert policy.deny_task_update(me, None, "hr") == "not_assignee"
    assert policy.holds(me, 20, None) and not policy.holds(me, None, "hr")
    assert policy.holds(hr, None, "hr")
    assert not policy.holds(principal(Role.EMPLOYEE, None), None, None)


def test_four_eyes_rule() -> None:
    me = principal(Role.HR_SPECIALIST, 1, user_id=70)
    assert policy.deny_approval(me, 70) == "self_approval"
    assert policy.deny_approval(me, 71) is None
    assert policy.deny_approval(me, None) is None


def test_access_list_rule() -> None:
    assert policy.deny_access_list(principal(Role.HR_ADMIN, 1), 9, frozenset()) is None
    assert policy.deny_access_list(principal(Role.MANAGER, 3), 9, frozenset({9})) is None
    assert (
        policy.deny_access_list(principal(Role.MANAGER, 3), 9, frozenset({8}))
        == "access_not_in_scope"
    )
    assert (
        policy.deny_access_list(principal(Role.EMPLOYEE, 9), 9, frozenset())
        == "access_not_in_scope"
    )
