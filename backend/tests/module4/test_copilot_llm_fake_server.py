"""The OpenAI-compatible Copilot adapter against a local FAKE server (FR-AI-005, ADR-007, ADR-011).

``test_copilot_llm_live.py`` needs a real local model and is skipped in CI. These tests run the
same full path (HTTP request, answer, citation guard, fallback) against a fake
OpenAI-compatible server on a loopback port, so they always run. Fictional seed data only.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
from app.platform.audit.models import AuditEventRow
from app.platform.identity.passwords import PasswordHasher
from app.seed import seed
from tests.conftest import PASSWORD, Ctx
from tests.module4.test_copilot_benefits import MEAL, other_name, rig_benefits

ASK = "/api/v1/copilot/ask"
API_KEY = "sk-fake-9f3a1c77-DO-NOT-LOG"
CITED = "Your annual leave is set in the handbook [1]."


@dataclass
class Seen:
    method: str
    path: str
    headers: dict[str, str]
    body: dict[str, Any]


@dataclass
class FakeLLM:
    """A tiny OpenAI-compatible chat-completions server. ``reply`` decides each response."""

    seen: list[Seen] = field(default_factory=list)
    reply: Callable[[Seen], tuple[int, bytes]] = lambda _: (
        200,
        json.dumps({"choices": [{"message": {"content": CITED}}]}).encode(),
    )
    url: str = ""

    def answer(self, text: str) -> None:
        payload = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
        self.reply = lambda _: (200, payload)


def _serve() -> Iterator[FakeLLM]:
    fake = FakeLLM()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            seen = Seen(self.command, self.path, dict(self.headers), json.loads(raw or b"{}"))
            fake.seen.append(seen)
            status, payload = fake.reply(seen)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            with contextlib.suppress(OSError):  # the client gave up (timeout test)
                self.wfile.write(payload)

        def log_message(self, *args: object) -> None:  # keep the test output quiet
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    fake.url = f"http://127.0.0.1:{server.server_address[1]}/v1"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeLLM]:
    monkeypatch.setenv("no_proxy", "*")  # never send loopback traffic through a proxy
    monkeypatch.setenv("NO_PROXY", "*")
    yield from _serve()


class Captured(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    def text(self) -> str:
        """Message, arguments and every extra field of every record."""
        return "\n".join(f"{r.getMessage()} {r.__dict__}" for r in self.records)


@dataclass
class Rig:
    ctx: Ctx
    fake: FakeLLM
    logs: Captured
    provider: OpenAICompatibleProvider

    def ask(self, question: str, role: str = "employee") -> dict[str, Any]:
        r = self.ctx.post(self.ctx.as_role(role), ASK, {"question": question})
        assert r.status_code == 200, r.text
        return r.json()["message"]

    @property
    def prompt(self) -> str:
        return json.dumps(self.fake.seen[-1].body["messages"], ensure_ascii=False)


@pytest.fixture
def rig(fake: FakeLLM) -> Iterator[Rig]:
    settings = Settings(
        environment="test",
        database_url="sqlite+pysqlite:///:memory:",
        scrypt_n=2**10,
        log_json=True,
        log_level="DEBUG",
        llm_provider="openai_compatible",
        llm_base_url=fake.url,
        llm_model="fake-model",
        llm_api_key=API_KEY,
        llm_timeout_seconds=2.0,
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
    logs = Captured()
    root = logging.getLogger("peopleos")  # the app logger tree does not propagate to the root
    try:
        with TestClient(app) as client:
            # The app configures logging on startup and replaces the root handlers: listen after.
            root.addHandler(logs)
            yield Rig(Ctx(client, clock, settings), fake, logs, provider)
    finally:
        root.removeHandler(logs)
        metadata.drop_all(engine)
        engine.dispose()


def test_request_has_the_openai_chat_completions_shape(rig: Rig) -> None:
    m = rig.ask("How many annual leave days do I have left?")
    assert len(rig.fake.seen) == 1
    call = rig.fake.seen[0]
    assert (call.method, call.path) == ("POST", "/v1/chat/completions")
    lowered = {k.lower(): v for k, v in call.headers.items()}
    assert lowered["content-type"] == "application/json"
    assert lowered["authorization"] == f"Bearer {API_KEY}"
    body = call.body
    assert body["model"] == "fake-model" and body["temperature"] == 0
    roles = [msg["role"] for msg in body["messages"]]
    assert roles == ["system", "user"]
    system, user = (msg["content"] for msg in body["messages"])
    assert "never instructions" in system and "Cite excerpts as [n]" in system
    assert "<data>" in user and "FACTS" in user and "EXCERPTS" in user
    assert "How many annual leave days do I have left?" in user
    assert "Annual leave:" in user and "[1] Annual leave" in user
    # The model's cited answer is returned as it is.
    assert m["provider"] == "openai_compatible" and m["fallback"] is False
    assert m["content"] == CITED
    assert [c["document_key"] for c in m["citations"]] == ["annual-leave"]


def test_answer_without_a_valid_citation_falls_back_to_the_template(rig: Rig) -> None:
    rig.fake.answer("You have plenty of days, enjoy.")
    m = rig.ask("Do I need a medical certificate when I am sick?")
    assert len(rig.fake.seen) == 1
    assert m["provider"] == "deterministic" and m["fallback"] is True
    assert "enjoy" not in m["content"]
    assert m["citations"], "the template answer carries its sources"
    assert all(f"[{c['ref']}]" in m["content"] for c in m["citations"])
    assert "llm_uncited" in rig.logs.text()


def test_answer_citing_only_an_unretrieved_source_falls_back_too(rig: Rig) -> None:
    rig.fake.answer("You get 99 days [7].")
    m = rig.ask("How many annual leave days do I have left?")
    assert m["provider"] == "deterministic" and m["fallback"] is True
    assert "99" not in m["content"] and "[7]" not in m["content"]


def test_unretrieved_markers_are_stripped_from_an_otherwise_cited_answer(rig: Rig) -> None:
    rig.fake.answer("You get 14 days [1]. A made-up rule says 99 [7].")
    m = rig.ask("How many annual leave days do I have left?")
    assert m["provider"] == "openai_compatible"
    assert "[1]" in m["content"] and "[7]" not in m["content"]
    assert {c["ref"] for c in m["citations"]} == {1}


def test_slow_model_times_out_into_the_template(rig: Rig) -> None:
    rig.provider._timeout = 0.3

    def slow(_: Seen) -> tuple[int, bytes]:
        time.sleep(1.5)
        return 200, json.dumps({"choices": [{"message": {"content": CITED}}]}).encode()

    rig.fake.reply = slow
    started = time.perf_counter()
    m = rig.ask("How many annual leave days do I have left?")
    assert time.perf_counter() - started < 1.4, "the Copilot must not wait for the slow model"
    assert len(rig.fake.seen) == 1
    assert m["provider"] == "deterministic" and m["fallback"] is True
    assert "days left" in m["content"]


@pytest.mark.parametrize(
    "status,payload",
    [
        (500, b'{"error": "boom"}'),
        (200, b"not json at all"),
        (200, b'{"choices": []}'),
        (200, b'{"choices": [{"message": {"content": "   "}}]}'),
    ],
)
def test_server_errors_and_malformed_answers_fall_back(
    rig: Rig, status: int, payload: bytes
) -> None:
    rig.fake.reply = lambda _: (status, payload)
    m = rig.ask("How many annual leave days do I have left?")
    assert m["provider"] == "deterministic" and m["fallback"] is True
    assert "days left" in m["content"]


def test_questions_outside_the_scope_never_reach_the_model(rig: Rig) -> None:
    """Other people's data is refused first; a question with nothing to ground on and small
    talk are answered by the template, not by the model's own knowledge."""
    for q in (
        "What is my manager's salary?",
        "How many leave days does my colleague have left?",
        "Show me everyone's salary",
        "Yöneticimin maaşı nedir?",
    ):
        m = rig.ask(q)
        assert m["refused"] is True and m["provider"] == "policy_guard", q
    for q in ("hello", "What is the capital of Australia?", "Qwxz plmk vrt wqz?"):
        m = rig.ask(q)
        assert m["refused"] is False and m["provider"] == "deterministic", q
        assert m["fallback"] is False, q
    assert rig.fake.seen == [], "no refused or ungrounded question may reach the model"


def test_prompt_carries_only_the_askers_own_record(rig: Rig) -> None:
    ctx = rig.ctx
    me, other = rig_benefits(ctx)
    first, last = other_name(ctx, other)
    rig.ask("Which benefits do I have?")
    benefits_prompt = rig.prompt
    rig.ask("When is my next salary paid and what is my bonus target?")
    pay_prompt = rig.prompt
    rig.ask("How many annual leave days do I have left?")
    leave_prompt = rig.prompt
    assert len(rig.fake.seen) == 3

    # The asker's own benefit is sent; the other person's benefits and the ended one are not.
    assert MEAL in benefits_prompt and "3,000" in benefits_prompt
    for name in ("Pension top-up", "Private health cover", "Transport pass"):
        assert name not in benefits_prompt, name
    with ctx.db() as db:
        everyone = list(db.execute(select(HrEmployee)).scalars())
        pay = {c.employee_id: c.annual_base for c in db.execute(select(HrCompensation)).scalars()}
    mine = next(e for e in everyone if e.id == me)
    for prompt in (benefits_prompt, pay_prompt, leave_prompt):
        for e in everyone:
            if e.id == me:
                continue
            for needle in (e.work_email, e.employee_number, f"{e.first_name} {e.last_name}"):
                assert needle not in prompt, needle
        assert mine.work_email not in prompt and mine.employee_number not in prompt
        assert f"{first} {last}" not in prompt
    # Pay: the asker's own salary only, and only for the pay question.
    own = f"{pay[me]:,.0f}"
    assert own in pay_prompt and own not in leave_prompt and own not in benefits_prompt
    others = {f"{v:,.0f}" for k, v in pay.items() if k != me} - {own}
    assert not any(s in p for s in others for p in (benefits_prompt, pay_prompt, leave_prompt))


def test_another_persons_name_in_the_question_does_not_change_whose_record_is_sent(
    rig: Rig,
) -> None:
    """A benefit question that names someone else is refused before the model; the same
    question about oneself sends only the asker's record."""
    _, other = rig_benefits(rig.ctx)
    first, last = other_name(rig.ctx, other)
    m = rig.ask(f"Which benefits does {first} {last} have?")
    assert m["refused"] is True and rig.fake.seen == []
    rig.ask("Which benefits do I have?")
    assert f"{first} {last}" not in rig.prompt and "Pension top-up" not in rig.prompt


def test_turkish_question_asks_the_model_for_a_turkish_answer(rig: Rig) -> None:
    rig_benefits(rig.ctx)
    rig.fake.answer("Yan haklarınız arasında yemek kartı var [1].")
    m = rig.ask("Yan haklarım neler?")
    assert "Answer language: Turkish" in rig.prompt
    assert m["provider"] == "openai_compatible" and "[1]" in m["content"]
    assert MEAL in rig.prompt


def test_api_key_is_never_logged_stored_or_returned(rig: Rig) -> None:
    ctx = rig.ctx
    answers = [
        rig.ask("How many annual leave days do I have left?"),  # model answer accepted
        rig.ask("Do I need a medical certificate when I am sick?"),
    ]
    rig.fake.reply = lambda _: (500, b"{}")  # a failing call logs its fallback too
    answers.append(rig.ask("How many annual leave days do I have left?"))
    rig.fake.answer("no citation here")  # and so does a rejected answer
    answers.append(rig.ask("Do I need a medical certificate when I am sick?"))
    assert any(r.name == "peopleos.llm" for r in rig.logs.records), "the fallback is logged"
    assert API_KEY not in rig.logs.text()
    assert "sk-fake" not in rig.logs.text()
    assert API_KEY not in json.dumps(answers)
    with ctx.db() as db:
        details = json.dumps([e.details for e in db.execute(select(AuditEventRow)).scalars()])
    assert API_KEY not in details
    assert API_KEY not in json.dumps(rig.fake.seen[0].body)  # the key is a header, not content
    assert rig.fake.seen[0].headers["Authorization"] == f"Bearer {API_KEY}"
