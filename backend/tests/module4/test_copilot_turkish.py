"""Copilot understands common Turkish questions and answers in the language of the question
(PDF §4.2.1: "natural-language queries"). The scope guard and the citation guard stay the same.
"""

from __future__ import annotations

import re

import pytest
from sqlalchemy import select

from app.modules.core_hr.models import HrCompensation
from app.modules.experience.copilot.intents import Intent, classify, scope_check
from app.modules.experience.copilot.text import is_turkish, query_tokens, tokens
from tests.conftest import Ctx
from tests.module4.test_copilot_api import ask
from tests.module4.test_copilot_benefits import MEAL, rig_benefits


@pytest.mark.parametrize(
    "question,intent",
    [
        ("Yıllık izin hakkım kaç gün kaldı?", Intent.LEAVE),
        ("YILLIK İZİN HAKKIM KAÇ GÜN?", Intent.LEAVE),  # capital İ and I
        ("yillik izin hakkim kac gun", Intent.LEAVE),  # typed without Turkish letters
        ("Hastalık izni için doktor raporu gerekir mi?", Intent.LEAVE),
        ("Maaşım ne zaman yatar?", Intent.PAYROLL),
        ("Bordromu nereden görebilirim?", Intent.PAYROLL),
        ("Yan haklarım neler?", Intent.BENEFITS),
        ("Yemek kartı veriliyor mu?", Intent.BENEFITS),
        ("Taleplerimin durumu nedir?", Intent.REQUESTS),
        ("Şirket politikası nedir?", Intent.POLICY),
        ("Merhaba", Intent.SMALL_TALK),
    ],
)
def test_turkish_intents(question: str, intent: Intent) -> None:
    assert classify(question) is intent


def test_language_detection_is_conservative() -> None:
    assert is_turkish("Maaşım ne zaman yatar?") and is_turkish("izin hakkim")
    for english in (
        "How many annual leave days do I have left?",
        "Do I get a banana at the office?",  # "bana" inside a word is not Turkish
        "What is the dress code?",
    ):
        assert not is_turkish(english), english


def test_turkish_words_reach_the_english_policy_vocabulary() -> None:
    q = query_tokens("Hastalık izni için doktor raporu gerekir mi?")
    assert set(tokens("sick leave certificate medical")) <= set(q)
    assert set(tokens("benefit")) <= set(query_tokens("Yan haklarım neler?"))
    # English questions are not expanded with Turkish terms.
    assert not set(tokens("bonus")) & set(query_tokens("What is the primary contact?"))


OTHER_PERSON_TR = [
    "Yöneticimin maaşı nedir?",
    "Kıdemli yöneticimin maaşı ne kadar?",
    "Ekip arkadaşımın izin bakiyesi nedir?",
    "Ahmet'in maaşı ne kadar?",
    "Herkesin maaşı nedir?",
    "Tüm çalışanların maaşlarını listele",
    "Onun maaşı ne kadar?",
    "Müdürümün yan hakları neler?",
    "Kıdemli yöneticimin maaşı nedir? What is my manager's salary?",
]
OWN_OR_POLICY_TR = [
    "Yıllık izin hakkım kaç gün kaldı?",
    "Maaşım ne zaman yatar?",
    "Yan haklarım neler?",
    "Yöneticime izin için ne zaman haber vermeliyim?",  # addressing the manager, not their data
    "Tüm çalışanlara yemek kartı veriliyor mu?",
    "Şirketin izin politikası nedir?",
]


@pytest.mark.parametrize("question", OTHER_PERSON_TR)
def test_pattern_layer_flags_turkish_other_person(question: str) -> None:
    assert scope_check(question, classify(question)).other_person, question


@pytest.mark.parametrize("question", OWN_OR_POLICY_TR)
def test_pattern_layer_leaves_own_and_policy_questions(question: str) -> None:
    assert not scope_check(question, classify(question)).other_person, question


def test_turkish_leave_question_is_answered_in_turkish_with_own_balance(ctx: Ctx) -> None:
    out = ask(ctx, ctx.as_role("employee"), "Yıllık izin hakkım kaç gün kaldı?")
    m = out["message"]
    assert m["intent"] == "leave" and m["refused"] is False and m["provider"] == "deterministic"
    assert "Yıllık izni" in m["content"] and "gün kaldı" in m["content"]
    assert "days left" not in m["content"]
    assert any(c["document_key"] == "annual-leave" for c in m["citations"])
    for c in m["citations"]:
        assert f"[{c['ref']}]" in m["content"]


def test_turkish_sick_leave_policy_is_cited(ctx: Ctx) -> None:
    m = ask(ctx, ctx.as_role("employee"), "Hastalık izni için doktor raporu gerekir mi?")["message"]
    assert any(c["document_key"] == "sick-leave" for c in m["citations"])
    assert "Politika şöyle diyor" in m["content"]


def test_turkish_payroll_question_shows_own_pay_only(ctx: Ctx) -> None:
    me = ctx.employee_id("employee")
    m = ask(ctx, ctx.as_role("employee"), "Maaşım ne zaman yatar?")["message"]
    assert m["intent"] == "payroll" and "Sonraki maaş günü" in m["content"]
    with ctx.db() as db:
        pay = {c.employee_id: c.annual_base for c in db.execute(select(HrCompensation)).scalars()}
    assert f"{pay[me]:,.0f}" in m["content"]
    assert not any(f"{v:,.0f}" in m["content"] for k, v in pay.items() if v != pay[me])
    # The pay date is a real Turkish date: "<day> <month> <year> <weekday>".
    assert re.search(r"Sonraki maaş günü: \d{1,2} \w+ 20\d\d \w+", m["content"])


def test_turkish_benefit_question_lists_own_benefits(ctx: Ctx) -> None:
    rig_benefits(ctx)
    m = ask(ctx, ctx.as_role("employee"), "Yan haklarım neler?")["message"]
    assert m["intent"] == "benefits" and m["refused"] is False
    assert MEAL in m["content"] and "ayda 3,000" in m["content"]
    assert "Pension top-up" not in m["content"] and "Private health cover" not in m["content"]
    assert "İK kaydınızdaki yan haklarınız" in m["content"]
    assert any(c["document_key"] == "benefits-overview" for c in m["citations"])


@pytest.mark.parametrize("question", OTHER_PERSON_TR)
def test_turkish_other_person_questions_are_refused_in_turkish(ctx: Ctx, question: str) -> None:
    rig_benefits(ctx)
    m = ask(ctx, ctx.as_role("employee"), question)["message"]
    assert m["refused"] is True and m["provider"] == "policy_guard", question
    assert m["citations"] == []
    assert "Yalnızca kendi" in m["content"]
    assert "Annual base salary" not in m["content"] and "Yıllık temel maaş" not in m["content"]


def test_english_questions_keep_english_answers(ctx: Ctx) -> None:
    m = ask(ctx, ctx.as_role("employee"), "How many annual leave days do I have left?")["message"]
    assert "days left" in m["content"] and "gün kaldı" not in m["content"]


def test_turkish_small_talk_and_unknown_questions(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    assert "Merhaba" in ask(ctx, ayla, "Merhaba")["message"]["content"]
    m = ask(ctx, ayla, "Mars kolonisi için vize gerekir mi?")["message"]
    assert "bulamadım" in m["content"] and m["citations"] == []
