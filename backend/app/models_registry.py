"""Imports every module's ORM models so Alembic and test fixtures see the full metadata."""

from app.core.db import Base
from app.modules.analytics import models as _analytics  # noqa: F401
from app.modules.core_hr import models as _core_hr  # noqa: F401
from app.modules.core_hr.attendance import models as _hr_attendance  # noqa: F401
from app.modules.core_hr.ess import models as _hr_ess  # noqa: F401
from app.modules.core_hr.hris import models as _hr_hris  # noqa: F401
from app.modules.core_hr.org import models as _hr_org  # noqa: F401
from app.modules.core_hr.payroll import models as _hr_payroll  # noqa: F401
from app.modules.experience.copilot import models as _xp_copilot  # noqa: F401
from app.modules.experience.decision import models as _xp_decision  # noqa: F401
from app.modules.experience.engagement import models as _xp_engagement  # noqa: F401
from app.modules.experience.workflows import models as _xp_workflows  # noqa: F401
from app.modules.talent import models as _talent  # noqa: F401
from app.modules.talent.career import models as _ta_career  # noqa: F401
from app.modules.talent.learning import models as _ta_learning  # noqa: F401
from app.modules.talent.lifecycle import models as _ta_lifecycle  # noqa: F401
from app.modules.talent.performance import models as _ta_performance  # noqa: F401
from app.modules.talent.recruiting import models as _ta_recruiting  # noqa: F401
from app.platform.audit import models as _audit  # noqa: F401
from app.platform.identity import models as _identity  # noqa: F401
from app.platform.notifications import models as _notifications  # noqa: F401

metadata = Base.metadata
