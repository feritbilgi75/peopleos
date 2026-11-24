"""Imports every module's ORM models so Alembic and test fixtures see the full metadata."""

from app.core.db import Base
from app.modules.core_hr import models as _core_hr  # noqa: F401
from app.modules.experience.copilot import models as _xp_copilot  # noqa: F401
from app.modules.experience.decision import models as _xp_decision  # noqa: F401
from app.modules.experience.engagement import models as _xp_engagement  # noqa: F401
from app.modules.experience.workflows import models as _xp_workflows  # noqa: F401
from app.modules.talent import models as _talent  # noqa: F401
from app.platform.audit import models as _audit  # noqa: F401
from app.platform.identity import models as _identity  # noqa: F401
from app.platform.notifications import models as _notifications  # noqa: F401

metadata = Base.metadata
