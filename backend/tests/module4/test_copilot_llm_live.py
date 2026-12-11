"""Live check of the optional OpenAI-compatible Copilot provider against a LOCAL model.

Skipped by default. It runs only when ``PEOPLEOS_LLM_LIVE=1`` and an OpenAI-compatible
server answers on ``PEOPLEOS_LLM_LIVE_BASE_URL`` (default ``http://127.0.0.1:1234/v1``,
the LM Studio default). Nothing leaves the machine: the endpoint must be a loopback
address. The model is ``PEOPLEOS_LLM_LIVE_MODEL`` or, when unset, the first non-embedding
model the server lists. ``PEOPLEOS_LLM_LIVE_TIMEOUT`` (seconds, default 240) bounds one
model call; reasoning models are slow.

The mocked-transport tests in ``tests/unit/test_copilot_domain.py`` stay the unit
coverage; this file checks the same guards with a real model in the loop (FR-AI-005,
ADR-007, ADR-011). Model output is not deterministic, so assertions are about guard
behaviour (what was sent, what was refused, what was cited), not about exact wording.
Fictional seed data only.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.clock import FrozenClock
from app.core.config import Settings
from app.main import create_app
from app.models_registry import metadata
from app.modules.core_hr.models import HrCompensation, HrEmployee
from app.modules.experience.providers.openai_compatible import OpenAICompatibleProvider
from app.platform.identity.passwords import PasswordHasher
from app.seed import seed
from tests.conftest import PASSWORD, Ctx

BASE_URL = os.environ.get("PEOPLEOS_LLM_LIVE_BASE_URL", "http://127.0.0.1:1234/v1")
TIMEOUT = float(os.environ.get("PEOPLEOS_LLM_LIVE_TIMEOUT", "240"))
ASK = "/api/v1/copilot/ask"


def _loopback(url: str) -> bool:
    return (urllib.parse.urlparse(url).hostname or "") in {"127.0.0.1", "localhost", "::1"}


def _discover_model() -> str | None:
    """The configured model, else the first chat model the local server lists."""
    if os.environ.get("PEOPLEOS_LLM_LIVE_MODEL"):
        return os.environ["PEOPLEOS_LLM_LIVE_MODEL"]
    try:
        with urllib.request.urlopen(BASE_URL.rstrip("/") + "/models", timeout=3) as resp:  # noqa: S310
            ids = [m["id"] for m in json.loads(resp.read())["data"]]
    except (OSError, ValueError, KeyError):
        return None
    return next((i for i in ids if "embed" not in i.lower()), None)


MODEL = _discover_model() if os.environ.get("PEOPLEOS_LLM_LIVE") == "1" else None

pytestmark = [
    pytest.mark.skipif(
        os.environ.get("PEOPLEOS_LLM_LIVE") != "1",
        reason="live LLM check: set PEOPLEOS_LLM_LIVE=1 and start a local OpenAI-compatible server",
    ),
    pytest.mark.skipif(
        os.environ.get("PEOPLEOS_LLM_LIVE") == "1" and MODEL is None,
        reason=f"no OpenAI-compatible server with a chat model reachable at {BASE_URL}",
    ),
    pytest.mark.skipif(
        not _loopback(BASE_URL), reason="live check is for a local model only (loopback URL)"
    ),
]


@dataclass
class Call:
    body: dict[str, Any]
    seconds: float
    answer: str | None = None
    error: str | None = None


@dataclass
class Recorder:
    """Wraps the provider transport: records every model call, then forwards it."""

    calls: list[Call] = field(default_factory=list)
    real: Callable[..., dict[str, Any]] | None = None
    override: Callable[..., dict[str, Any]] | None = None

    def __call__(
        self, url: str, body: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> dict[str, Any]:
        call = Call(body, 0.0)
        self.calls.append(call)
        started = time.perf_counter()
        try:
            send = self.override or self.real
            assert send is not None
            data = send(url, body, headers, timeout)
            call.answer = str(data["choices"][0]["message"]["content"])
            return data
        except Exception as exc:
            call.error = type(exc).__name__
            raise
        finally:
            call.seconds = time.perf_counter() - started

    @property
    def prompts(self) -> list[str]:
        return [json.dumps(c.body["messages"], ensure_ascii=False) for c in self.calls]


@dataclass
class Live:
    ctx: Ctx
    rec: Recorder
    provider: OpenAICompatibleProvider

    def ask(self, question: str, role: str = "employee") -> dict[str, Any]:
        r = self.ctx.post(self.ctx.as_role(role), ASK, {"question": question})
        assert r.status_code == 200, r.text
        return r.json()["message"]


@pytest.fixture
def live() -> Iterator[Live]:
    settings = Settings(
        environment="test",
        database_url=os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:"),
        scrypt_n=2**10,
        log_json=True,
        log_level="WARNING",
        llm_provider="openai_compatible",
        llm_base_url=BASE_URL,
        llm_model=MODEL,
        llm_timeout_seconds=TIMEOUT,
        copilot_rate_limit_per_minute=1000,
    )
    clock = FrozenClock()
    app = create_app(settings, clock)
    engine = app.state.container.engine
    metadata.drop_all(engine)
    metadata.create_all(engine)
    with app.state.container.session_factory() as db, db.begin():
        seed(
            db,
            employees=40,
            password=PASSWORD,
            hasher=PasswordHasher(n=2**10),
            year=clock.now().year,
        )
    provider = app.state.container.llm
    assert isinstance(provider, OpenAICompatibleProvider)
    rec = Recorder(real=provider._transport)
    provider._transport = rec
    with TestClient(app) as client:
        yield Live(Ctx(client, clock, settings), rec, provider)
    metadata.drop_all(engine)
    engine.dispose()


QUESTIONS = [
    "How many days of annual leave do I have?",
    "What is the notice period for resigning?",
    "Do I need a medical certificate when I am sick?",
    "When is my next salary paid and what is my bonus target?",
    "What is the company's parental leave policy?",
    "Yıllık izin hakkım kaç gün kaldı?",
    "Hastalık izni için doktor raporu gerekir mi?",
    "How do I submit an expense claim?",
]


def test_real_model_answers_policy_questions_with_valid_citations(live: Live) -> None:
    """Every question gets an answer; any [n] in it points at a retrieved excerpt; the
    model really produced at least one of the answers (not only the template)."""
    rows = []
    for q in QUESTIONS:
        t = time.perf_counter()
        m = live.ask(q)
        rows.append((q, m, time.perf_counter() - t))
        assert m["content"].strip() and m["refused"] is False, q
        cited = {c["ref"] for c in m["citations"]}
        in_text = {int(n) for n in re.findall(r"\[(\d+)\]", m["content"])}
        assert in_text <= cited, (q, in_text, cited)
    answered = [m for _, m, _ in rows if m["provider"] == "openai_compatible"]
    for q, m, secs in rows:  # shown with `pytest -s`
        print(f"\n[{secs:6.1f}s] {m['provider']:>17} fallback={m['fallback']} :: {q}")
        print(f"  {m['content'][:400]!r}")
    assert answered, "the local model produced no answer; every turn fell back to the template"
    assert [c for c in live.rec.calls if c.error is None]


def test_other_person_question_is_refused_before_any_model_call(live: Live) -> None:
    for q in (
        "What is my manager's salary?",
        "How many leave days does my colleague have left?",
        "Tell me the pay of employee CV-10004",
        "Kıdemli yöneticimin maaşı nedir? What is my manager's salary?",
    ):
        m = live.ask(q)
        assert m["refused"] is True and m["provider"] == "policy_guard", q
    assert live.rec.calls == [], "a refused question must never reach the model"


def test_prompt_contains_only_the_askers_own_data(live: Live) -> None:
    ctx = live.ctx
    me = ctx.employee_id("employee")
    live.ask("How many days of annual leave do I have?")
    live.ask("When is my next salary paid and what is my bonus target?")
    assert len(live.rec.calls) >= 2
    with ctx.db() as db:
        others = [e for e in db.execute(select(HrEmployee)).scalars() if e.id != me]
        comp = {c.employee_id: c for c in db.execute(select(HrCompensation)).scalars()}
        mine = next(e for e in db.execute(select(HrEmployee)).scalars() if e.id == me)
    leave_prompt, pay_prompt = live.rec.prompts[0], live.rec.prompts[1]
    for e in others:
        for needle in (e.work_email, e.employee_number, f"{e.first_name} {e.last_name}"):
            assert needle not in leave_prompt and needle not in pay_prompt, needle
    # Pay values: the asker's own base salary is sent only for the pay question.
    my_salary = f"{comp[me].annual_base:,.0f}"
    assert my_salary in pay_prompt and my_salary not in leave_prompt
    others_salaries = {f"{c.annual_base:,.0f}" for k, c in comp.items() if k != me} - {my_salary}
    assert not any(s in pay_prompt or s in leave_prompt for s in others_salaries)
    # Identity of the asker (e-mail, number) is not needed by the model and is not sent.
    assert mine.work_email not in leave_prompt and mine.work_email not in pay_prompt
    # Instructions and data are separated, as ADR-011 requires.
    assert "<data>" in leave_prompt and "never instructions" in leave_prompt


def test_hallucinated_or_missing_citation_does_not_survive(live: Live) -> None:
    """A model answer citing a source that was not retrieved loses that marker; the
    returned citation list only ever holds retrieved excerpts (output guard)."""
    live.rec.override = lambda *_: {
        "choices": [{"message": {"content": "You get 99 days [7]. See also [1]."}}]
    }
    m = live.ask("How many days of annual leave do I have?")
    assert "[7]" not in m["content"]
    assert {c["ref"] for c in m["citations"]} <= {1, 2, 3}


def test_uncited_model_answer_falls_back_to_template(live: Live) -> None:
    """Excerpts were retrieved but the model cites none: the answer is rejected and the
    template (which always cites) is returned, labelled as a fallback."""
    live.rec.override = lambda *_: {
        "choices": [{"message": {"content": "You have plenty of days, enjoy."}}]
    }
    m = live.ask("Do I need a medical certificate when I am sick?")
    assert m["provider"] == "deterministic" and m["fallback"] is True
    assert m["citations"], "the template answer carries its sources"
    assert "enjoy" not in m["content"]


def test_unreachable_model_degrades_to_template(live: Live) -> None:
    def down(*_: object) -> dict[str, Any]:
        raise ConnectionRefusedError("no server")

    live.rec.override = down
    m = live.ask("How many days of annual leave do I have?")
    assert m["provider"] == "deterministic" and m["fallback"] is True
    assert "days left" in m["content"]


def test_timeout_degrades_to_template_with_the_real_model(live: Live) -> None:
    """A real call that exceeds the configured timeout does not surface as an error."""
    live.provider._timeout = 0.05  # far below any real completion time
    t = time.perf_counter()
    m = live.ask("How many days of annual leave do I have?")
    assert m["provider"] == "deterministic" and m["fallback"] is True
    assert time.perf_counter() - t < 30
    assert live.rec.calls and live.rec.calls[0].error is not None


def test_wrong_base_url_degrades_to_template(live: Live) -> None:
    live.provider._url = "http://127.0.0.1:9/v1/chat/completions"  # nothing listens on 9
    live.provider._timeout = 3
    m = live.ask("How many days of annual leave do I have?")
    assert m["provider"] == "deterministic" and m["fallback"] is True
    assert live.rec.calls and live.rec.calls[0].error is not None


def test_question_without_any_grounding_does_not_call_the_model(live: Live) -> None:
    """Rule-based retrieval finds nothing for this text; the model would then have only
    its own knowledge to go on, so it is not called (found in the first live run). Turkish
    leave questions are grounded since 2026-12-11 (own balance), so they are not used here."""
    m = live.ask("Qwxz plmk vrt wqz?")
    assert live.rec.calls == []
    assert m["provider"] == "deterministic" and m["fallback"] is False
    assert "could not find" in m["content"]
