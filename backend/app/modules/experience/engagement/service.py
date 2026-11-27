"""Engagement application service (PDF §4.2.4; FR-ENGAGE-001…006)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr.ports import CoreHRDirectory
from app.modules.experience.engagement import aggregation, sentiment
from app.modules.experience.engagement.models import (
    XpRecognition,
    XpSurvey,
    XpSurveyAnswer,
    XpSurveyParticipation,
    XpSurveyQuestion,
    XpSurveyResponse,
)
from app.modules.experience.support import deny, record
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Permission, Principal
from app.platform.notifications.service import EventPublisher

RECOGNITION_VALUES = ("teamwork", "customer_focus", "ownership", "learning", "integrity")
_ALL_MEMBERS = 2**31 - 1  # "no limit" for the directory search port
OTHER_DEPARTMENTS = "Other departments"


class InvalidSurvey(AppError):
    status_code = 422
    code = "invalid_survey"


@dataclass(frozen=True)
class QuestionView:
    id: int
    ordinal: int
    kind: str
    prompt: str


@dataclass(frozen=True)
class SurveyView:
    id: int
    title: str
    description: str
    anonymous: bool
    status: str
    audience: str
    questions: list[QuestionView]
    responded: bool
    responses: int | None  # None when below the anonymity threshold (non-managers)
    opened_at: datetime | None
    closed_at: datetime | None


@dataclass
class GroupResult:
    label: str
    responses: int | None
    suppressed: bool
    questions: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class SurveyResults:
    survey: SurveyView
    min_group_size: int
    overall: GroupResult
    departments: list[GroupResult]


@dataclass(frozen=True)
class FeedbackItem:
    survey_title: str
    question: str
    text: str
    sentiment: str


@dataclass(frozen=True)
class RecognitionView:
    id: int
    from_name: str
    to_employee_id: int
    to_name: str
    value: str
    message: str
    created_at: datetime


class EngagementService:
    def __init__(
        self,
        db: Session,
        directory: CoreHRDirectory,
        accounts: AccountDirectory,
        publisher: EventPublisher,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
        min_group_size: int,
    ) -> None:
        self._db = db
        self._dir = directory
        self._accounts = accounts
        self._pub = publisher
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._k = min_group_size

    # --- Helpers -------------------------------------------------------------------

    def _department_of(self, p: Principal) -> int | None:
        if p.employee_id is None:
            return None
        e = self._dir.get(p.employee_id)
        return e.department_id if e else None

    def _eligible(self, p: Principal, s: XpSurvey) -> bool:
        if p.employee_id is None or not p.has(Permission.EXPERIENCE_USE):
            return False
        return s.audience_department_id is None or s.audience_department_id == self._department_of(
            p
        )

    def _questions(self, survey_id: int) -> list[XpSurveyQuestion]:
        return list(
            self._db.execute(
                select(XpSurveyQuestion)
                .where(XpSurveyQuestion.survey_id == survey_id)
                .order_by(XpSurveyQuestion.ordinal)
            ).scalars()
        )

    def _count(self, survey_id: int) -> int:
        return int(
            self._db.execute(
                select(func.count())
                .select_from(XpSurveyResponse)
                .where(XpSurveyResponse.survey_id == survey_id)
            ).scalar_one()
        )

    def _view(self, p: Principal, s: XpSurvey, dept_names: dict[int, str]) -> SurveyView:
        responded = self._db.get(XpSurveyParticipation, (s.id, p.user_id)) is not None
        count = self._count(s.id) if p.has(Permission.ENGAGEMENT_MANAGE) else None
        return SurveyView(
            id=s.id,
            title=s.title,
            description=s.description,
            anonymous=s.anonymous,
            status=s.status,
            audience=dept_names.get(s.audience_department_id, "Everyone")
            if s.audience_department_id
            else "Everyone",
            questions=[
                QuestionView(q.id, q.ordinal, q.kind, q.prompt) for q in self._questions(s.id)
            ],
            responded=responded,
            responses=count,
            opened_at=s.opened_at,
            closed_at=s.closed_at,
        )

    def _department_accounts(self, department_id: int) -> list[int]:
        """User ids of active accounts in a department: one member lookup and one account
        lookup, instead of one employee query per account."""
        members, _ = self._dir.search(
            query=None, department_id=department_id, limit=_ALL_MEMBERS, offset=0
        )
        accounts = self._accounts.for_employees(e.id for e in members)
        return sorted(a.user_id for a in accounts.values())

    def _dept_names(self) -> dict[int, str]:
        return {d.id: d.name for d in self._dir.departments()}

    def _survey(self, survey_id: int) -> XpSurvey:
        s = self._db.get(XpSurvey, survey_id)
        if s is None:
            raise NotFound("Survey not found.")
        return s

    # --- Surveys ------------------------------------------------------------------

    def surveys(self, p: Principal) -> list[SurveyView]:
        names = self._dept_names()
        rows = self._db.execute(select(XpSurvey).order_by(XpSurvey.id.desc())).scalars()
        out = []
        for s in rows:
            if p.has(Permission.ENGAGEMENT_MANAGE) or (
                s.status != "draft" and self._eligible(p, s)
            ):
                out.append(self._view(p, s, names))
        return out

    def survey(self, p: Principal, survey_id: int) -> SurveyView:
        s = self._survey(survey_id)
        if not p.has(Permission.ENGAGEMENT_MANAGE) and (
            s.status == "draft" or not self._eligible(p, s)
        ):
            raise NotFound("Survey not found.")
        return self._view(p, s, self._dept_names())

    def create_survey(
        self,
        p: Principal | None,
        *,
        title: str,
        description: str,
        anonymous: bool,
        audience_department_id: int | None,
        questions: list[dict[str, str]],
        created_by_user_id: int | None = None,
    ) -> XpSurvey:
        if not title.strip():
            raise InvalidSurvey("Give the survey a title.")
        if not 1 <= len(questions) <= 15:
            raise InvalidSurvey("A survey needs between 1 and 15 questions.")
        for q in questions:
            if q.get("kind") not in ("scale", "text") or not str(q.get("prompt", "")).strip():
                raise InvalidSurvey("Each question needs a prompt and a type (scale or text).")
        if audience_department_id is not None and audience_department_id not in self._dept_names():
            raise InvalidSurvey("Unknown department.")
        s = XpSurvey(
            title=title.strip(),
            description=description.strip(),
            anonymous=anonymous,
            status="draft",
            audience_department_id=audience_department_id,
            created_by_user_id=p.user_id if p else (created_by_user_id or 0),
            created_at=self._clock.now(),
        )
        self._db.add(s)
        self._db.flush()
        for i, q in enumerate(questions, start=1):
            self._db.add(
                XpSurveyQuestion(
                    survey_id=s.id, ordinal=i, kind=q["kind"], prompt=q["prompt"].strip()
                )
            )
        self._db.flush()
        if p is not None:
            record(
                self._audit,
                self._meta,
                p,
                "survey.created",
                f"survey:{s.id}",
                {"anonymous": anonymous, "questions": len(questions)},
            )
        return s

    def create_survey_view(self, p: Principal, **kwargs: Any) -> SurveyView:
        return self._view(p, self.create_survey(p, **kwargs), self._dept_names())

    def set_status(self, p: Principal | None, survey_id: int, status: str) -> XpSurvey:
        s = self._db.execute(
            select(XpSurvey).where(XpSurvey.id == survey_id).with_for_update()
        ).scalar_one_or_none()
        if s is None:
            raise NotFound("Survey not found.")
        allowed = {("draft", "open"), ("open", "closed")}
        if (s.status, status) not in allowed:
            raise Conflict(
                f"A {s.status} survey cannot be set to {status}.", code="invalid_transition"
            )
        now = self._clock.now()
        s.status = status
        if status == "open":
            s.opened_at = now
            if s.audience_department_id is None:
                recipients = [a.user_id for a in self._accounts.all_workforce()]
            else:
                recipients = self._department_accounts(s.audience_department_id)
            if recipients:
                self._pub.publish(
                    "survey.opened",
                    recipients=recipients,
                    title=f"New survey: {s.title}",
                    body="Your answers are anonymous." if s.anonymous else "Share your view.",
                    link=f"/surveys/{s.id}",
                )
        else:
            s.closed_at = now
        if p is not None:
            record(self._audit, self._meta, p, f"survey.{status}", f"survey:{s.id}")
        return s

    def set_status_view(self, p: Principal, survey_id: int, status: str) -> SurveyView:
        return self._view(p, self.set_status(p, survey_id, status), self._dept_names())

    def respond(
        self,
        p: Principal,
        survey_id: int,
        answers: dict[int, Any],
    ) -> None:
        s = self._survey(survey_id)
        if s.status != "open" or not self._eligible(p, s):
            raise NotFound("This survey is not open to you.")
        questions = self._questions(s.id)
        rows: list[XpSurveyAnswer] = []
        response_id = str(uuid.uuid4())
        for q in questions:
            raw = answers.get(q.id)
            if q.kind == "scale":
                if not (isinstance(raw, int) and not isinstance(raw, bool) and 1 <= raw <= 5):
                    raise InvalidSurvey(f"Answer “{q.prompt}” with a value from 1 to 5.")
                rows.append(
                    XpSurveyAnswer(
                        id=str(uuid.uuid4()), response_id=response_id, question_id=q.id, score=raw
                    )
                )
            else:
                text = str(raw or "").strip()
                if len(text) > 1000:
                    raise InvalidSurvey("Written answers can be at most 1,000 characters.")
                if text:
                    sent = sentiment.analyse(text)
                    rows.append(
                        XpSurveyAnswer(
                            id=str(uuid.uuid4()),
                            response_id=response_id,
                            question_id=q.id,
                            text=text,
                            sentiment_label=sent.label,
                            sentiment_score=sent.score,
                        )
                    )
        unknown = set(answers) - {q.id for q in questions}
        if unknown:
            raise InvalidSurvey("The answers do not match this survey's questions.")
        try:
            with self._db.begin_nested():
                self._db.add(XpSurveyParticipation(survey_id=s.id, user_id=p.user_id))
                self._db.flush()
        except IntegrityError as exc:
            raise Conflict(
                "You have already answered this survey.", code="already_responded"
            ) from exc
        self._db.add(
            XpSurveyResponse(
                id=response_id,
                survey_id=s.id,
                department_id=self._department_of(p),
                respondent_user_id=None if s.anonymous else p.user_id,
                submitted_on=self._clock.now().date(),
            )
        )
        self._db.flush()
        self._db.add_all(rows)
        self._db.flush()
        # Named surveys: participation only, never the answers or the response id.
        # Anonymous surveys write no event: a person and an exact time next to a
        # date-only response would weaken anonymity; the participation row alone stops
        # double voting.
        if not s.anonymous:
            record(self._audit, self._meta, p, "survey.responded", f"survey:{s.id}")

    # --- Results ------------------------------------------------------------------

    def results(self, p: Principal, survey_id: int) -> SurveyResults:
        s = self._survey(survey_id)
        manage = p.has(Permission.ENGAGEMENT_MANAGE)
        if not manage and s.status == "draft":
            raise NotFound("Survey not found.")
        own_dept = self._department_of(p)
        if not manage and own_dept is None:
            raise deny(self._audit, self._meta, p, f"survey:{s.id}:results", "no_department")
        names = self._dept_names()
        questions = self._questions(s.id)
        responses = list(
            self._db.execute(
                select(XpSurveyResponse).where(XpSurveyResponse.survey_id == s.id)
            ).scalars()
        )
        answers = list(
            self._db.execute(
                select(XpSurveyAnswer)
                .join(XpSurveyResponse, XpSurveyResponse.id == XpSurveyAnswer.response_id)
                .where(XpSurveyResponse.survey_id == s.id)
            ).scalars()
        )
        dept_of = {r.id: r.department_id for r in responses}
        by_q: dict[int, list[XpSurveyAnswer]] = defaultdict(list)
        for a in answers:
            by_q[a.question_id].append(a)

        def group(label: str, members: set[str]) -> GroupResult:
            n = len(members)
            if not aggregation.visible(n, self._k):
                return GroupResult(label, None, True)
            g = GroupResult(label, n, False)
            for q in questions:
                qa = [a for a in by_q[q.id] if a.response_id in members]
                if q.kind == "scale":
                    st = aggregation.scale_stats([a.score for a in qa if a.score is not None])
                    g.questions.append(
                        {
                            "question_id": q.id,
                            "prompt": q.prompt,
                            "kind": q.kind,
                            "responses": st.responses,
                            "average": st.average,
                            "distribution": st.distribution,
                        }
                    )
                else:
                    tt = aggregation.text_stats([a.sentiment_label or "neutral" for a in qa])
                    g.questions.append(
                        {
                            "question_id": q.id,
                            "prompt": q.prompt,
                            "kind": q.kind,
                            "responses": tt.responses,
                            "sentiment": tt.sentiment,
                        }
                    )
            return g

        if manage:
            overall = group("Everyone", set(dept_of))
            by_dept: dict[int | None, set[str]] = defaultdict(set)
            for r, d in dept_of.items():
                by_dept[d].add(r)
            shown = {d: ids for d, ids in by_dept.items() if d is not None and len(ids) >= self._k}
            pooled = set(dept_of).difference(*shown.values())
            # Complementary suppression: "Everyone" minus the shown departments equals the
            # pool, so a pool below k would expose the hidden groups. Fold the smallest
            # shown departments into it until it reaches k.
            while pooled and len(pooled) < self._k and shown:
                smallest = min(shown, key=lambda d: (len(shown[d]), names.get(d or 0, "")))
                pooled |= shown.pop(smallest)
            depts = [
                group(names.get(d or 0, "Unknown department"), ids)
                for d, ids in sorted(shown.items(), key=lambda kv: names.get(kv[0] or 0, ""))
            ]
            if pooled:
                depts.append(group(OTHER_DEPARTMENTS, pooled))
        else:
            # Managers see only their own department, only above the threshold, and only
            # once the survey is closed: two looks at a live survey would differ by the
            # answers of whoever responded in between.
            mine = {r for r, rd in dept_of.items() if rd == own_dept}
            label = names.get(own_dept or 0, "Your department")
            overall = group(label, mine) if s.status == "closed" else GroupResult(label, None, True)
            depts = []
        return SurveyResults(self._view(p, s, names), self._k, overall, depts)

    def feedback(self, survey_id: int | None) -> list[FeedbackItem]:
        """Written answers, without any respondent or department information, and only
        from surveys whose total responses reach the anonymity threshold."""
        surveys = {s.id: s for s in self._db.execute(select(XpSurvey)).scalars()}
        eligible = {sid for sid in surveys if self._count(sid) >= self._k}
        if survey_id is not None:
            eligible &= {survey_id}
        if not eligible:
            return []
        rows = self._db.execute(
            select(XpSurveyAnswer, XpSurveyQuestion)
            .join(XpSurveyQuestion, XpSurveyQuestion.id == XpSurveyAnswer.question_id)
            .where(XpSurveyQuestion.survey_id.in_(eligible), XpSurveyAnswer.text.is_not(None))
            .order_by(XpSurveyAnswer.id)  # random UUIDs: no submission order
            .limit(200)
        ).all()
        return [
            FeedbackItem(
                surveys[q.survey_id].title, q.prompt, a.text or "", a.sentiment_label or "neutral"
            )
            for a, q in rows
        ]

    # --- Recognition ----------------------------------------------------------------

    def recognise(
        self, p: Principal, to_employee_id: int, value: str, message: str
    ) -> RecognitionView:
        if value not in RECOGNITION_VALUES:
            raise InvalidSurvey("Choose one of the company values.")
        message = message.strip()
        if not 3 <= len(message) <= 500:
            raise InvalidSurvey("Write a message between 3 and 500 characters.")
        if p.employee_id is not None and p.employee_id == to_employee_id:
            raise InvalidSurvey("Recognition is for colleagues, not yourself.")
        emp = self._dir.get(to_employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        r = XpRecognition(
            from_user_id=p.user_id,
            to_employee_id=to_employee_id,
            value=value,
            message=message,
            created_at=self._clock.now(),
        )
        self._db.add(r)
        self._db.flush()
        acc = self._accounts.for_employees([to_employee_id]).get(to_employee_id)
        if acc is not None:
            self._pub.publish(
                "recognition.given",
                recipients=[acc.user_id],
                title=f"{p.display_name} recognised you",
                body=message[:200],
                link="/recognition",
            )
        record(self._audit, self._meta, p, "recognition.given", f"employee:{to_employee_id}")
        return self._recognition_views([r])[0]

    def recognition_feed(self, limit: int = 30) -> list[RecognitionView]:
        rows = list(
            self._db.execute(
                select(XpRecognition)
                .order_by(XpRecognition.created_at.desc(), XpRecognition.id.desc())
                .limit(limit)
            ).scalars()
        )
        return self._recognition_views(rows)

    def _recognition_views(self, rows: list[XpRecognition]) -> list[RecognitionView]:
        users = self._accounts.by_ids(r.from_user_id for r in rows)
        out = []
        for r in rows:
            emp = self._dir.get(r.to_employee_id)
            out.append(
                RecognitionView(
                    r.id,
                    users[r.from_user_id].display_name
                    if r.from_user_id in users
                    else "Former user",
                    r.to_employee_id,
                    f"{emp.first_name} {emp.last_name}" if emp else "Former employee",
                    r.value,
                    r.message,
                    r.created_at,
                )
            )
        return out

    def open_surveys_waiting(self, p: Principal) -> int:
        return sum(
            1
            for s in self.surveys(p)
            if s.status == "open" and not s.responded and self._eligible(p, self._survey(s.id))
        )
