"""QA-REL: the request transaction commits *before* the HTTP response starts.

Found during benchmarking: with FastAPI's default dependency scope the commit ran after
the response was sent, so a client could receive 200 for a login whose session row was
not yet committed (and a failing commit would have been hidden behind a success). The
DB dependency now uses scope="function" (app/platform/identity/deps.py).

TestClient waits for the whole ASGI call, so ordering is observed at the ASGI level:
we record when Session.commit runs and when "http.response.start" is sent.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from tests.conftest import EMAILS, PASSWORD, Ctx


def test_login_commits_before_response_starts(ctx: Ctx, monkeypatch) -> None:
    events: list[str] = []
    original_commit = Session.commit

    def recording_commit(self: Session) -> None:
        original_commit(self)
        events.append("commit")

    monkeypatch.setattr(Session, "commit", recording_commit)

    app = ctx.client.app
    inner = app.middleware_stack or app.build_middleware_stack()

    async def observed(scope, receive, send):  # type: ignore[no-untyped-def]
        async def send_wrapper(message):  # type: ignore[no-untyped-def]
            if message["type"] == "http.response.start":
                events.append("response.start")
            await send(message)

        await inner(scope, receive, send_wrapper)

    monkeypatch.setattr(app, "middleware_stack", observed)
    r = ctx.client.post(
        "/api/v1/auth/login", json={"email": EMAILS["employee"], "password": PASSWORD}
    )
    assert r.status_code == 200
    assert "commit" in events and "response.start" in events
    assert events.index("commit") < events.index("response.start"), events
