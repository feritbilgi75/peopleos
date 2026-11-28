"""Module 2 performance: 360 feedback and continuous notes (application service).

Anonymity: a 360 answer is stored without the person who wrote it (see ``models.py``).
The request row says who still owes an answer. Nothing links a request to an answer, no
timestamp is kept for answering, and the notification and audit event for an answer never
name the person the answer is about. A summary is shown only above the minimum count and
only after the feedback phase has closed; the asker and the subject's managers cannot answer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from app.core.exceptions import Conflict, NotFound
from app.modules.talent.performance import cycle as cycle_rules
from app.modules.talent.performance import feedback as rules
from app.modules.talent.performance import policy
from app.modules.talent.performance.models import (
    TaFeedbackNote,
    TaFeedbackRequest,
    TaFeedbackResponse,
)
from app.modules.talent.performance.service import (
    InvalidPerformance,
    PerformanceBase,
    person_name,
)
from app.platform.identity.permissions import Principal


@dataclass(frozen=True)
class PendingRequestView:
    id: int
    cycle_id: int
    cycle_name: str
    subject_employee_id: int
    subject_name: str
    subject_job_title: str
    due_on: date | None


@dataclass(frozen=True)
class SentRequestView:
    cycle_id: int
    cycle_name: str
    subject_employee_id: int
    subject_name: str
    provider_names: list[str]
    requested: int
    answered: int | None  # hidden below the minimum, like the summary
    minimum: int


@dataclass(frozen=True)
class CompetencyAverage:
    key: str
    label: str
    average: float


@dataclass(frozen=True)
class Summary360View:
    cycle_id: int
    subject_employee_id: int
    subject_name: str
    responses: int
    minimum: int
    suppressed: bool
    averages: list[CompetencyAverage]
    overall_average: float | None
    comments: list[str]


@dataclass(frozen=True)
class NoteView:
    id: int
    from_employee_id: int
    from_name: str
    to_employee_id: int
    to_name: str
    kind: str
    text: str
    visibility: str
    created_at: datetime


@dataclass(frozen=True)
class NotePage:
    items: list[NoteView]
    total: int
    limit: int
    offset: int


def _feedback_error(exc: rules.FeedbackRuleError) -> InvalidPerformance:
    return InvalidPerformance(exc.message, code=exc.code, field=exc.field)


class FeedbackService(PerformanceBase):
    # --- 360 requests ---------------------------------------------------------------

    def _require_feedback_open(self, status: str) -> None:
        if not cycle_rules.allows(status, "feedback"):
            raise Conflict(
                "360 feedback is not open in this phase of the cycle.", code="wrong_phase"
            )

    def request_feedback(
        self,
        p: Principal,
        cycle_id: int,
        subject_id: int | None,
        provider_ids: list[int],
        due_on: date | None,
    ) -> int:
        me = self._me(p)
        subject = subject_id if subject_id is not None else me
        self._employee_or_404(subject)
        c = self._cycle(p, cycle_id)
        reason = policy.deny_feedback_request(p, subject, self._chain(subject))
        if reason is not None:
            raise self._deny(p, f"cycle:{c.id}:feedback:{subject}", reason)
        self._require_feedback_open(c.status)
        asked = self._repo.asked_providers(c.id, subject)
        try:
            rules.check_providers(
                subject,
                provider_ids,
                already_asked=len(asked),
                not_allowed={me, *self._chain(subject)},
            )
        except rules.FeedbackRuleError as exc:
            raise _feedback_error(exc) from exc
        again = asked & set(provider_ids)
        if again:
            raise Conflict("Some of these people were already asked.", code="already_requested")
        for pid in provider_ids:
            if self._employee(pid) is None:
                raise InvalidPerformance(
                    "One of the people does not exist.",
                    code="provider_unknown",
                    field="provider_employee_ids",
                )
        today = self._clock.now().date()
        for pid in provider_ids:
            self._repo.add(
                TaFeedbackRequest(
                    cycle_id=c.id,
                    subject_employee_id=subject,
                    provider_employee_id=pid,
                    requested_by_user_id=p.user_id,
                    status="requested",
                    due_on=due_on,
                    created_on=today,
                )
            )
        subject_name = self._name(subject)
        self._notify(
            provider_ids,
            "feedback.requested",
            f"Feedback requested about {subject_name}",
            "Your answer is anonymous.",
            "/performance/feedback",
        )
        self._record(p, "feedback.requested", f"employee:{subject}", {"count": len(provider_ids)})
        return len(provider_ids)

    def pending_for_me(self, p: Principal) -> list[PendingRequestView]:
        me = self._me(p)
        out: list[PendingRequestView] = []
        for r in self._repo.pending_for_provider(me):
            c = self._repo.cycle(r.cycle_id)
            if c is None or not cycle_rules.allows(c.status, "feedback"):
                continue
            e = self._employee(r.subject_employee_id)
            out.append(
                PendingRequestView(
                    r.id,
                    c.id,
                    c.name,
                    r.subject_employee_id,
                    person_name(e),
                    e.job_title if e else "",
                    r.due_on,
                )
            )
        return out

    def sent_by_me(self, p: Principal) -> list[SentRequestView]:
        groups: dict[tuple[int, int], list[TaFeedbackRequest]] = {}
        for r in self._repo.requests_sent(p.user_id):
            groups.setdefault((r.cycle_id, r.subject_employee_id), []).append(r)
        out: list[SentRequestView] = []
        for (cycle_id, subject), rows in groups.items():
            c = self._repo.cycle(cycle_id)
            if c is None:
                continue
            answered = sum(1 for r in rows if r.status == "answered")
            names = sorted(self._name(r.provider_employee_id) for r in rows)
            out.append(
                SentRequestView(
                    cycle_id,
                    c.name,
                    subject,
                    self._name(subject),
                    names,
                    len(rows),
                    answered if answered >= rules.MIN_RESPONSES else None,
                    rules.MIN_RESPONSES,
                )
            )
        return out

    def respond(
        self, p: Principal, request_id: int, ratings: dict[str, int], comments: str | None
    ) -> None:
        me = self._me(p)
        req = self._repo.request(request_id)
        if req is None:
            raise NotFound("Feedback request not found.")
        if req.provider_employee_id != me:
            raise self._deny(p, f"feedback_request:{req.id}", "not_provider")
        if req.status == "answered":
            raise Conflict("You already answered this request.", code="already_answered")
        c = self._repo.cycle(req.cycle_id)
        assert c is not None
        self._require_feedback_open(c.status)
        try:
            rules.check_answer(ratings, comments)
        except rules.FeedbackRuleError as exc:
            raise _feedback_error(exc) from exc
        text = (comments or "").strip() or None
        if text is not None and len(text) > rules.MAX_NOTE:
            raise InvalidPerformance(
                "That comment is too long.", code="comment_length", field="comments"
            )
        # The answer row has no provider and no time; only the request row changes status.
        self._repo.add(
            TaFeedbackResponse(
                id=str(uuid.uuid4()),
                cycle_id=req.cycle_id,
                subject_employee_id=req.subject_employee_id,
                ratings=dict(ratings),
                comments=text,
                submitted_on=self._clock.now().date(),
            )
        )
        req.status = "answered"
        # No subject in the audit row: it records that this person answered something.
        self._record(p, "feedback.submitted", f"cycle:{req.cycle_id}")

    def summary(self, p: Principal, cycle_id: int, employee_id: int) -> Summary360View:
        e = self._employee_or_404(employee_id)
        c = self._cycle(p, cycle_id)
        reason = policy.deny_feedback_summary(
            p, employee_id, self._chain(employee_id), c.status == "released"
        )
        if reason is not None:
            raise self._deny(p, f"cycle:{c.id}:feedback:{employee_id}", reason)
        if not rules.summary_open(c.status):
            # Even HR waits: a summary read while answers still arrive gives each new one
            # away by difference. Once closed, no answer can be added (see ``respond``).
            raise Conflict("Hidden until feedback closes.", code="summary_hidden_until_closed")
        answers = [
            (dict(r.ratings or {}), r.comments) for r in self._repo.responses(c.id, employee_id)
        ]
        s = rules.summarise([({k: int(v) for k, v in a.items()}, t) for a, t in answers])
        return Summary360View(
            cycle_id=c.id,
            subject_employee_id=employee_id,
            subject_name=person_name(e),
            responses=s.responses,
            minimum=s.minimum,
            suppressed=s.suppressed,
            averages=[
                CompetencyAverage(k, cycle_rules.COMPETENCY_LABELS[k], v)
                for k, v in s.averages.items()
            ],
            overall_average=s.overall_average,
            comments=s.comments,
        )

    # --- continuous notes -----------------------------------------------------------

    def create_note(
        self, p: Principal, to_employee_id: int, text: str, visibility: str, kind: str
    ) -> NoteView:
        me = self._me(p)
        if to_employee_id == me:
            raise InvalidPerformance(
                "Write to a colleague, not to yourself.", code="note_self", field="to_employee_id"
            )
        self._employee_or_404(to_employee_id)
        text = text.strip()
        if not text or len(text) > rules.MAX_NOTE:
            raise InvalidPerformance(
                f"Write between 1 and {rules.MAX_NOTE} characters.",
                code="note_length",
                field="text",
            )
        if visibility not in ("private", "shared") or kind not in ("note", "recognition"):
            raise InvalidPerformance("Unknown note type.", field="visibility")
        n = TaFeedbackNote(
            from_employee_id=me,
            to_employee_id=to_employee_id,
            kind=kind,
            text=text,
            visibility=visibility,
            created_at=self._clock.now(),
        )
        self._repo.add(n)
        # The notification never carries the text: a private note stays out of the outbox.
        verb = "recognised you" if kind == "recognition" else "sent you feedback"
        self._notify(
            [to_employee_id],
            "feedback.note_created",
            f"{p.display_name} {verb}",
            "Open Feedback to read it.",
            "/performance/feedback",
        )
        self._record(
            p,
            "feedback.note_created",
            f"employee:{to_employee_id}",
            {"kind": kind, "visibility": visibility},
        )
        return self._note_view(n)

    def _note_view(self, n: TaFeedbackNote) -> NoteView:
        return NoteView(
            id=n.id,
            from_employee_id=n.from_employee_id,
            from_name=self._name(n.from_employee_id),
            to_employee_id=n.to_employee_id,
            to_name=self._name(n.to_employee_id),
            kind=n.kind,
            text=n.text,
            visibility=n.visibility,
            created_at=n.created_at,
        )

    def notes(self, p: Principal, box: str, limit: int, offset: int) -> NotePage:
        """``received``: written to me. ``sent``: written by me. ``team``: about people I
        manage (private notes included). ``shared``: shared notes, visible to everyone."""
        me = self._me(p)
        if box == "received":
            rows, total = self._repo.notes(to_ids=[me], limit=limit, offset=offset)
        elif box == "sent":
            rows, total = self._repo.notes(from_id=me, limit=limit, offset=offset)
        elif box == "team":
            reports = sorted(self._people.reports_of(me))
            if not reports:
                return NotePage([], 0, limit, offset)
            rows, total = self._repo.notes(to_ids=reports, limit=limit, offset=offset)
        else:
            rows, total = self._repo.notes(shared_only=True, limit=limit, offset=offset)
        return NotePage([self._note_view(n) for n in rows], total, limit, offset)
