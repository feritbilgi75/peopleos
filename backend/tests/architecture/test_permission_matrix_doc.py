"""The permission matrix document must match ROLE_PERMISSIONS in code, row for row."""

from __future__ import annotations

from pathlib import Path

from app.platform.identity.permissions import ROLE_PERMISSIONS, Permission, Role

DOC = Path(__file__).resolve().parents[3] / "docs" / "security" / "PERMISSION_MATRIX.md"
ROLE_COLUMNS = (
    Role.EMPLOYEE,
    Role.MANAGER,
    Role.HR_SPECIALIST,
    Role.HR_ADMIN,
    Role.SYSTEM_ADMIN,
    Role.AUDITOR,
)


def _doc_rows() -> dict[str, frozenset[Role]]:
    rows: dict[str, frozenset[Role]] = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        name = cells[0].strip("`")
        granted = frozenset(r for r, c in zip(ROLE_COLUMNS, cells[1:7], strict=True) if "✔" in c)
        rows[name] = granted
    return rows


def test_every_permission_has_one_doc_row_that_matches_code() -> None:
    rows = _doc_rows()
    assert set(rows) == {p.value for p in Permission}
    for perm in Permission:
        in_code = frozenset(r for r in Role if perm in ROLE_PERMISSIONS[r])
        assert rows[perm.value] == in_code, perm.value


def test_module_1_to_3_add_37_permissions() -> None:
    assert len(Permission) == 15 + 37
