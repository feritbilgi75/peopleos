"""Request form schemas and validation (pure domain).

A workflow definition carries a list of field specs (data, editable in the builder).
Submitted payloads are validated against it server-side; the UI renders the same spec.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

FIELD_TYPES = frozenset({"text", "textarea", "date", "number", "select"})
MAX_TEXT = {"text": 200, "textarea": 2000}


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    type: str
    required: bool = True
    options: tuple[str, ...] = ()

    @staticmethod
    def from_dict(d: dict[str, Any]) -> FieldSpec:
        return FieldSpec(
            name=str(d["name"]),
            label=str(d["label"]),
            type=str(d["type"]),
            required=bool(d.get("required", True)),
            options=tuple(str(o) for o in d.get("options", ())),
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "label": self.label,
            "type": self.type,
            "required": self.required,
        }
        if self.options:
            out["options"] = list(self.options)
        return out


class FormError(ValueError):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def check_schema(fields: list[FieldSpec]) -> None:
    """Validate a definition's field list (used by the workflow builder)."""
    seen: set[str] = set()
    if len(fields) > 20:
        raise FormError("fields", "A form can have at most 20 fields.")
    for f in fields:
        if not f.name.isidentifier() or len(f.name) > 40:
            raise FormError(f.name or "fields", "Field names must be short identifiers.")
        if f.name in seen:
            raise FormError(f.name, "Field names must be unique.")
        seen.add(f.name)
        if f.type not in FIELD_TYPES:
            raise FormError(f.name, f"Unknown field type {f.type!r}.")
        if f.type == "select" and not f.options:
            raise FormError(f.name, "A choice field needs at least one option.")
        if not f.label.strip():
            raise FormError(f.name, "Every field needs a label.")


def validate_payload(fields: list[FieldSpec], payload: dict[str, Any]) -> dict[str, Any]:
    """Return a cleaned payload containing only declared fields, or raise FormError."""
    cleaned: dict[str, Any] = {}
    for f in fields:
        raw = payload.get(f.name)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if f.required:
                raise FormError(f.name, f"{f.label} is required.")
            continue
        if f.type in ("text", "textarea"):
            value = str(raw).strip()
            if len(value) > MAX_TEXT[f.type]:
                raise FormError(f.name, f"{f.label} is too long.")
            cleaned[f.name] = value
        elif f.type == "date":
            try:
                cleaned[f.name] = date.fromisoformat(str(raw)).isoformat()
            except ValueError as exc:
                raise FormError(f.name, f"{f.label} must be a date (YYYY-MM-DD).") from exc
        elif f.type == "number":
            try:
                num = Decimal(str(raw))
            except InvalidOperation as exc:
                raise FormError(f.name, f"{f.label} must be a number.") from exc
            if not num.is_finite() or abs(num) > Decimal("1000000000"):
                raise FormError(f.name, f"{f.label} is out of range.")
            cleaned[f.name] = str(num)
        elif f.type == "select":
            if str(raw) not in f.options:
                raise FormError(f.name, f"{f.label} must be one of the listed options.")
            cleaned[f.name] = str(raw)
    return cleaned


def working_days(start: date, end: date) -> int:
    """Monday–Friday days between two dates, inclusive (public holidays not modelled)."""
    if end < start:
        return 0
    days = (end - start).days + 1
    full_weeks, rest = divmod(days, 7)
    count = full_weeks * 5
    for i in range(rest):
        if (start.weekday() + i) % 7 < 5:
            count += 1
    return count
