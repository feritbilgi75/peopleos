"""HR Copilot application service (PDF §4.2.1; FR-AI-001…006).

Pipeline per question (MODULE4_IMPLEMENTATION_PLAN.md §3):
1. classify intent with deterministic rules;
2. refuse questions about other people's pay or leave (audited);
3. fetch facts through ports, always for the asker's own employee id;
4. retrieve policy chunks the asker's role may read (filtered in SQL);
5. compose with the configured LLMProvider (deterministic by default);
6. strip citations that do not point at a retrieved chunk;
7. persist the turn in the asker's own conversation; audit metadata only.
"""

from __future__ import annotations

import logging
import time
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import AppError, NotFound
from app.modules.core_hr.ports import BenefitsDirectory, CoreHRDirectory
from app.modules.experience.copilot import knowledge
from app.modules.experience.copilot.intents import Intent, classify, scope_check
from app.modules.experience.copilot.models import (
    XpConversation,
    XpMessage,
    XpPolicyChunk,
    XpPolicyDocument,
)
from app.modules.experience.copilot.text import (
    bm25,
    chunk_markdown,
    enforce_citations,
    is_turkish,
    query_tokens,
    tokens,
)
from app.modules.experience.ports import (
    CompositionRequest,
    Excerpt,
    Fact,
    LLMProvider,
)
from app.modules.experience.support import deny, record
from app.modules.experience.workflows.repository import WorkflowRepository
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal

log = logging.getLogger("peopleos.copilot")

INTENT_CATEGORY = {
    Intent.LEAVE: "leave",
    Intent.PAYROLL: "payroll",
    Intent.BENEFITS: "benefits",
    Intent.ONBOARDING: "onboarding",
}
STATE_LABEL = {
    "pending_approval": "waiting for approval",
    "in_progress": "approved, follow-up in progress",
    "approved": "approved",
    "rejected": "not approved",
    "completed": "completed",
    "cancelled": "cancelled",
    "submitted": "submitted",
}
STATE_LABEL_TR = {
    "pending_approval": "onay bekliyor",
    "in_progress": "onaylandı, süreç devam ediyor",
    "approved": "onaylandı",
    "rejected": "onaylanmadı",
    "completed": "tamamlandı",
    "cancelled": "iptal edildi",
    "submitted": "gönderildi",
}
LEAVE_TYPE_TR = {"annual": "Yıllık", "sick": "Hastalık", "personal": "Kişisel", "parental": "Doğum"}
MONTHS_TR = [
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
]
WEEKDAYS_TR = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
REFUSAL = (
    "I can only share your own pay, leave and benefits information. Questions about another "
    "person's record go to the People team, who can check whether you may see it."
)
REFUSAL_TR = (
    "Yalnızca kendi maaş, izin ve yan hak bilgilerinizi paylaşabilirim. Başka birinin "
    "kaydıyla ilgili sorular, görme yetkinizi kontrol edebilecek İnsan Kaynakları ekibine gider."
)


class InvalidPolicy(AppError):
    status_code = 422
    code = "invalid_policy"


@dataclass(frozen=True)
class Citation:
    ref: int
    chunk_id: int
    document_key: str
    document_title: str
    heading: str
    version: int


@dataclass(frozen=True)
class MessageView:
    id: int
    role: str
    content: str
    intent: str | None
    provider: str | None
    citations: list[dict[str, Any]]
    refused: bool
    fallback: bool
    created_at: datetime


@dataclass(frozen=True)
class ConversationView:
    id: int
    title: str
    updated_at: datetime


@dataclass(frozen=True)
class PolicyView:
    key: str
    version: int
    title: str
    category: str
    visibility: str
    summary: str
    published_at: datetime
    body: str | None = None


def next_pay_date(today: date) -> date:
    """Last working day of the month (policy: payroll calendar); next month if passed."""

    def last_working(y: int, m: int) -> date:
        d = date(y, m, monthrange(y, m)[1])
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return d

    d = last_working(today.year, today.month)
    if d < today:
        y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
        d = last_working(y, m)
    return d


def _num(v: Decimal) -> str:
    """12.0 → "12", 2.5 → "2.5"."""
    return f"{v:f}".rstrip("0").rstrip(".") if "." in f"{v:f}" else f"{v:f}"


def _money(v: Decimal, currency: str) -> str:
    return f"{v:,.0f} {currency}"


class CopilotService:
    def __init__(
        self,
        db: Session,
        directory: CoreHRDirectory,
        benefits: BenefitsDirectory,
        workflows: WorkflowRepository,
        provider: LLMProvider,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._db = db
        self._dir = directory
        self._benefits = benefits
        self._wf = workflows
        self._provider = provider
        self._audit = audit
        self._clock = clock
        self._meta = meta

    # --- Asking ------------------------------------------------------------------

    def ask(
        self, p: Principal, question: str, conversation_id: int | None
    ) -> tuple[int, MessageView]:
        question = " ".join(question.split())
        conv = self._conversation_for(p, conversation_id, question)
        now = self._clock.now()
        self._db.add(
            XpMessage(
                conversation_id=conv.id,
                role="user",
                content=question,
                citations=[],
                facts_used=[],
                created_at=now,
            )
        )
        intent = classify(question)
        language = "tr" if is_turkish(question) else "en"
        refused_reason = self._refusal_reason(p, question, intent)
        started = time.perf_counter()
        fallback = False
        citations: list[Citation] = []
        facts: list[Fact] = []
        if refused_reason:
            text, provider = (REFUSAL_TR if language == "tr" else REFUSAL), "policy_guard"
            record(
                self._audit,
                self._meta,
                p,
                "copilot.refused",
                f"conversation:{conv.id}",
                {"intent": intent.value, "reason": refused_reason},
            )
        else:
            facts = self._facts(p, intent, language)
            excerpts, citations = (
                self._retrieve(p, question, intent) if intent is not Intent.SMALL_TALK else ([], [])
            )
            comp = self._provider.compose(
                CompositionRequest(
                    question=question,
                    intent=intent.value,
                    asker_first_name=p.display_name.split(" ")[0],
                    facts=tuple(facts),
                    excerpts=tuple(excerpts),
                    language=language,
                )
            )
            text, used = enforce_citations(comp.text, {c.ref for c in citations})
            citations = [c for c in citations if c.ref in used]
            provider, fallback = comp.provider, comp.fallback_reason is not None
        latency = int((time.perf_counter() - started) * 1000)
        msg = XpMessage(
            conversation_id=conv.id,
            role="assistant",
            content=text,
            intent=intent.value,
            provider=provider,
            citations=[c.__dict__ for c in citations],
            facts_used=[f.label for f in facts],
            refused=refused_reason is not None,
            fallback=fallback,
            latency_ms=latency,
            created_at=self._clock.now(),
        )
        self._db.add(msg)
        conv.updated_at = self._clock.now()
        self._db.flush()
        # Metadata only: the question and answer text are never written to logs or audit.
        record(
            self._audit,
            self._meta,
            p,
            "copilot.answered",
            f"conversation:{conv.id}",
            {
                "intent": intent.value,
                "provider": provider,
                "citations": len(citations),
                "facts": len(facts),
                "refused": refused_reason is not None,
            },
        )
        log.info(
            "copilot_answered",
            extra={"intent": intent.value, "provider": provider, "latency_ms": latency},
        )
        return conv.id, self._message_view(msg)

    def _conversation_for(
        self, p: Principal, conversation_id: int | None, question: str
    ) -> XpConversation:
        if conversation_id is not None:
            conv = self._db.get(XpConversation, conversation_id)
            if conv is None or conv.owner_user_id != p.user_id:
                raise NotFound("Conversation not found.")
            return conv
        now = self._clock.now()
        conv = XpConversation(
            owner_user_id=p.user_id,
            title=question[:117] + ("…" if len(question) > 117 else ""),
            created_at=now,
            updated_at=now,
        )
        self._db.add(conv)
        self._db.flush()
        return conv

    def _refusal_reason(self, p: Principal, question: str, intent: Intent) -> str | None:
        check = scope_check(question, intent)
        if check.other_person:
            return check.reason
        for name in check.names:
            matches, _ = self._dir.search(query=name, department_id=None, limit=20, offset=0)
            lowered = name.lower()
            if any(
                e.id != p.employee_id and lowered in (e.first_name.lower(), e.last_name.lower())
                for e in matches
            ):
                return "names_another_employee"
        return None

    def _facts(self, p: Principal, intent: Intent, language: str = "en") -> list[Fact]:
        """Facts about the asker only. The employee id comes from the session, never
        from the question text."""
        emp_id = p.employee_id
        if emp_id is None:
            return []
        tr = language == "tr"
        today = self._clock.now().date()
        facts: list[Fact] = []
        if intent is Intent.LEAVE:
            for b in self._dir.leave_balances(emp_id, today.year):
                pending = self._wf.pending_leave_days(p.user_id, b.leave_type, today.year)
                left, total = _num(b.remaining_days), _num(b.entitled_days)
                if tr:
                    label = f"{LEAVE_TYPE_TR.get(b.leave_type, b.leave_type.capitalize())} izni"
                    value = f"{b.year} yılında {total} günden {left} gün kaldı"
                    if pending:
                        value += f" ({pending} gün daha talep edildi, onay bekliyor)"
                else:
                    label = f"{b.leave_type.capitalize()} leave"
                    value = f"{left} of {total} days left in {b.year}"
                    if pending:
                        value += f" ({pending} more days requested, waiting for approval)"
                facts.append(Fact(label, value))
        elif intent is Intent.PAYROLL:
            comp = self._dir.compensation(emp_id)
            if comp is not None:
                if tr:
                    facts += [
                        Fact("Maaş derecesi", comp.pay_grade),
                        Fact("Yıllık temel maaş", _money(comp.annual_base, comp.currency)),
                        Fact(
                            "Prim hedefi",
                            f"temel maaşın yüzde {_num(comp.bonus_target_pct)} kadarı",
                        ),
                    ]
                else:
                    facts += [
                        Fact("Pay grade", comp.pay_grade),
                        Fact("Annual base salary", _money(comp.annual_base, comp.currency)),
                        Fact("Bonus target", f"{_num(comp.bonus_target_pct)}% of base salary"),
                    ]
            pay = next_pay_date(today)
            # `%-d` is glibc-only (ValueError on Windows): build the day without it.
            if tr:
                day = f"{pay.day} {MONTHS_TR[pay.month - 1]} {pay.year}"
                facts.append(Fact("Sonraki maaş günü", f"{day} {WEEKDAYS_TR[pay.weekday()]}"))
            else:
                facts.append(Fact("Next pay date", f"{pay:%A} {pay.day} {pay:%B %Y}"))
        elif intent is Intent.BENEFITS:
            facts += self._benefit_facts(emp_id, today, tr)
        elif intent in (Intent.REQUESTS, Intent.ONBOARDING):
            rows = self._wf.instances_of(p.user_id, limit=5)
            if intent is Intent.ONBOARDING:
                cats = {
                    r.definition_id: (
                        d.category if (d := self._wf.definition(r.definition_id)) else ""
                    )
                    for r in rows
                }
                rows = [r for r in rows if cats[r.definition_id] == "onboarding"]
            labels = STATE_LABEL_TR if tr else STATE_LABEL
            facts += [Fact(r.title, labels.get(r.state, r.state)) for r in rows]
            if not rows and intent is Intent.REQUESTS:
                facts.append(
                    Fact("Talepler", "Henüz bir talep göndermediniz")
                    if tr
                    else Fact("Requests", "You have not submitted any requests yet")
                )
        return facts

    def _benefit_facts(self, emp_id: int, today: date, tr: bool) -> list[Fact]:
        """The asker's own active benefit enrolments (never another person's: the id is
        the session's)."""
        rows = self._benefits.active_benefits(emp_id, f"{today:%Y-%m}")
        if not rows:
            return [
                Fact("Yan haklar", "Kaydınızda etkin yan hak yok")
                if tr
                else Fact("Benefits", "No active benefit on your record")
            ]
        comp = self._dir.compensation(emp_id)
        currency = comp.currency if comp is not None else ""
        facts = []
        for b in rows:
            amount = f"{b.monthly_value:,.0f} {currency}".strip()
            if tr:
                value = f"ayda {amount}, {'vergiye tabi' if b.taxable else 'vergiden muaf'}, "
                value += f"{b.start_period} döneminden beri"
            else:
                value = f"{amount} a month, {'taxable' if b.taxable else 'not taxable'}, "
                value += f"since {b.start_period}"
            facts.append(Fact(b.plan_name, value))
        return facts

    def _retrieve(
        self, p: Principal, question: str, intent: Intent, k: int = 3
    ) -> tuple[list[Excerpt], list[Citation]]:
        rows = self._db.execute(
            select(XpPolicyChunk, XpPolicyDocument)
            .join(XpPolicyDocument, XpPolicyDocument.id == XpPolicyChunk.document_id)
            .where(
                XpPolicyChunk.is_current.is_(True),
                # Authorisation happens here, before anything reaches the provider.
                XpPolicyChunk.visibility.in_(knowledge.visible_levels(p)),
            )
            .order_by(XpPolicyChunk.id)
        ).all()
        if not rows:
            return [], []
        docs = [tokens(f"{d.title} {c.heading} {c.heading} {c.text}") for c, d in rows]
        scored = bm25(query_tokens(question), docs)
        category = INTENT_CATEGORY.get(intent)
        ranked = sorted(
            (
                (s.score * (1.3 if rows[s.index][1].category == category else 1.0), s.index)
                for s in scored
            ),
            key=lambda x: (-x[0], x[1]),
        )
        if not ranked:
            return [], []
        best = ranked[0][0]
        chosen = [i for score, i in ranked if score >= max(1.0, best * 0.6)][:k]
        excerpts, cites = [], []
        for ref, i in enumerate(chosen, start=1):
            c, d = rows[i]
            excerpts.append(Excerpt(ref, c.id, d.title, c.heading, c.text))
            cites.append(Citation(ref, c.id, d.key, d.title, c.heading, d.version))
        return excerpts, cites

    # --- History -----------------------------------------------------------------

    def conversations(self, p: Principal) -> list[ConversationView]:
        rows = self._db.execute(
            select(XpConversation)
            .where(XpConversation.owner_user_id == p.user_id)
            .order_by(XpConversation.updated_at.desc(), XpConversation.id.desc())
            .limit(50)
        ).scalars()
        return [ConversationView(c.id, c.title, c.updated_at) for c in rows]

    def messages(self, p: Principal, conversation_id: int) -> list[MessageView]:
        conv = self._db.get(XpConversation, conversation_id)
        # 404, not 403: another user's conversation must not even be confirmed to exist.
        if conv is None or conv.owner_user_id != p.user_id:
            raise NotFound("Conversation not found.")
        rows = self._db.execute(
            select(XpMessage).where(XpMessage.conversation_id == conv.id).order_by(XpMessage.id)
        ).scalars()
        return [self._message_view(m) for m in rows]

    @staticmethod
    def _message_view(m: XpMessage) -> MessageView:
        return MessageView(
            m.id,
            m.role,
            m.content,
            m.intent,
            m.provider,
            list(m.citations or []),
            m.refused,
            m.fallback,
            m.created_at,
        )

    # --- Policy knowledge base ---------------------------------------------------------

    def policies(self, p: Principal) -> list[PolicyView]:
        rows = self._db.execute(
            select(XpPolicyDocument)
            .where(
                XpPolicyDocument.is_current.is_(True),
                XpPolicyDocument.visibility.in_(knowledge.visible_levels(p)),
            )
            .order_by(XpPolicyDocument.category, XpPolicyDocument.title)
        ).scalars()
        return [self._policy_view(d) for d in rows]

    def policy(self, p: Principal, key: str, version: int | None = None) -> PolicyView:
        q = select(XpPolicyDocument).where(XpPolicyDocument.key == key)
        q = (
            q.where(XpPolicyDocument.version == version)
            if version
            else q.where(XpPolicyDocument.is_current.is_(True))
        )
        d = self._db.execute(q).scalar_one_or_none()
        if d is None:
            raise NotFound("Policy not found.")
        if not knowledge.can_read(p, d.visibility):
            raise deny(self._audit, self._meta, p, f"policy:{key}", "visibility")
        return self._policy_view(d, with_body=True)

    def versions(self, key: str) -> list[PolicyView]:
        rows = self._db.execute(
            select(XpPolicyDocument)
            .where(XpPolicyDocument.key == key)
            .order_by(XpPolicyDocument.version.desc())
        ).scalars()
        out = [self._policy_view(d) for d in rows]
        if not out:
            raise NotFound("Policy not found.")
        return out

    def publish_policy(
        self,
        p: Principal | None,
        *,
        key: str,
        title: str,
        category: str,
        visibility: str,
        summary: str,
        body: str,
    ) -> PolicyView:
        """Publish a new version; older versions stay readable for audit (FR-AI-004)."""
        if visibility not in knowledge.VISIBILITY:
            raise InvalidPolicy("Choose who can read this policy.")
        if category not in knowledge.CATEGORIES:
            raise InvalidPolicy("Choose a policy category.")
        key = key.strip().lower()
        if not key.replace("-", "").isalnum() or len(key) > 60:
            raise InvalidPolicy("The policy key may contain letters, digits and hyphens only.")
        chunks = chunk_markdown(body)
        if not chunks:
            raise InvalidPolicy("The policy text is empty.")
        latest = self._db.execute(
            select(XpPolicyDocument.version)
            .where(XpPolicyDocument.key == key)
            .order_by(XpPolicyDocument.version.desc())
            .limit(1)
        ).scalar_one_or_none()
        self._db.execute(
            update(XpPolicyDocument).where(XpPolicyDocument.key == key).values(is_current=False)
        )
        old_ids = select(XpPolicyDocument.id).where(XpPolicyDocument.key == key)
        self._db.execute(
            update(XpPolicyChunk)
            .where(XpPolicyChunk.document_id.in_(old_ids))
            .values(is_current=False)
        )
        doc = XpPolicyDocument(
            key=key,
            version=(latest or 0) + 1,
            title=title.strip(),
            category=category,
            visibility=visibility,
            summary=summary.strip(),
            body=body,
            is_current=True,
            published_at=self._clock.now(),
            published_by_user_id=p.user_id if p else None,
        )
        self._db.add(doc)
        self._db.flush()
        for i, (heading, text) in enumerate(chunks):
            self._db.add(
                XpPolicyChunk(
                    document_id=doc.id,
                    ordinal=i,
                    heading=heading[:160],
                    text=text,
                    visibility=visibility,
                    is_current=True,
                )
            )
        self._db.flush()
        if p is not None:
            record(
                self._audit,
                self._meta,
                p,
                "policy.published",
                f"policy:{key}",
                {"version": doc.version, "visibility": visibility, "chunks": len(chunks)},
            )
        return self._policy_view(doc, with_body=True)

    @staticmethod
    def _policy_view(d: XpPolicyDocument, *, with_body: bool = False) -> PolicyView:
        return PolicyView(
            d.key,
            d.version,
            d.title,
            d.category,
            d.visibility,
            d.summary,
            d.published_at,
            d.body if with_body else None,
        )
