"""talent: FastAPI dependencies shared by several slices (presentation).

Slice-specific services are built in the slice's own folder, not here.
"""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.talent.hooks import HireListener
from app.platform.identity.deps import DB, get_container


def get_hire_listener(db: Session = DB, c: Container = Depends(get_container)) -> HireListener:
    """The listener recruiting calls after a final hire decision (no-op until WP-2b)."""
    return c.ports.hire_listener(db)
