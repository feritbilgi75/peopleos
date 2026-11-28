"""Contract of the SkillsDirectory port that Module 4 depends on (MODULE2_PLAN.md 2.1).

Module 2 turned the skills fixture into a real module. The port, its DTOs and the SQL
adapter must not drift: Module 4 decision support reads them. The expected lists below
are written out on purpose. Changing a port needs the lead, and this test.
"""

from __future__ import annotations

import dataclasses
import inspect

from app.modules.talent import ports
from app.modules.talent.adapters import SqlSkillsDirectory

# Method name -> parameter names after ``self``, and the written return type.
PROTOCOL_METHODS = {
    "skills": ((), "list[SkillDTO]"),
    "profile": (("employee_id",), "dict[str, int]"),
    "profiles": (("employee_ids",), "dict[int, dict[str, int]]"),
    "courses": ((), "list[CourseDTO]"),
}
SKILL_DTO_FIELDS = [("key", "str"), ("name", "str"), ("category", "str")]
COURSE_DTO_FIELDS = [
    ("key", "str"),
    ("title", "str"),
    ("skill_key", "str"),
    ("target_level", "int"),
    ("hours", "int"),
]


def _methods(cls: type) -> dict[str, tuple[tuple[str, ...], str]]:
    out = {}
    for name, fn in inspect.getmembers(cls, inspect.isfunction):
        if name.startswith("_"):
            continue
        sig = inspect.signature(fn)
        params = tuple(p for p in sig.parameters if p != "self")
        out[name] = (params, str(sig.return_annotation))
    return out


def test_skills_directory_signatures_frozen() -> None:
    assert _methods(ports.SkillsDirectory) == PROTOCOL_METHODS


def test_dto_fields_frozen() -> None:
    def fields(dto: type) -> list[tuple[str, str]]:
        return [(f.name, str(f.type)) for f in dataclasses.fields(dto)]

    assert fields(ports.SkillDTO) == SKILL_DTO_FIELDS
    assert fields(ports.CourseDTO) == COURSE_DTO_FIELDS
    for dto in (ports.SkillDTO, ports.CourseDTO):
        assert dto.__dataclass_params__.frozen  # type: ignore[attr-defined]


def test_sql_adapter_keeps_the_protocol_shape() -> None:
    """``SqlSkillsDirectory`` stays at its import path with the same four methods."""
    assert _methods(SqlSkillsDirectory) == PROTOCOL_METHODS


def test_port_carries_no_personal_fields() -> None:
    names = {f.name for dto in (ports.SkillDTO, ports.CourseDTO) for f in dataclasses.fields(dto)}
    for forbidden in ("age", "gender", "birth_date", "nationality", "email", "name_of_employee"):
        assert forbidden not in names
