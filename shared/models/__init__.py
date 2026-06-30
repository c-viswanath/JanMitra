"""JanMitra shared Pydantic models.

These mirror the canonical SQL schema in ``janmitra_schema.sql`` exactly.
Models are grouped by schema section:

* identity      — GROUP 1 (social registry, households, ID mappings, consent)
* programs      — GROUP 2 (departments, programs, eligibility, beneficiaries, entitlements)
* payments      — GROUP 3 (financial addresses, disbursements)
* grievances    — GROUP 4 (categories, SLA policies, grievances, events)
* conversation  — GROUP 5 (conversations, messages, agent actions)
* audit         — GROUP 6 (audit log, eval runs)
* views         — helper views (v_sla_breaches, v_pending_payments)

Each sibling module declares ``__all__``. Sibling modules may not all
exist yet during Phase 1 scaffolding; the star-imports are resolved at
runtime once each file is in place. Import failures from missing
modules are silenced here so that partial scaffolds keep working.
"""

from __future__ import annotations

# Optional sibling modules — re-export when available. We swallow
# ImportError so an incomplete scaffold doesn't block downstream code
# that only needs the identity models.
import contextlib

# Identity group is authored in this task — required.
from .identity import *  # noqa: F403

with contextlib.suppress(ImportError):
    from .programs import *  # noqa: F403

with contextlib.suppress(ImportError):
    from .payments import *  # noqa: F403

with contextlib.suppress(ImportError):
    from .grievances import *  # noqa: F403

with contextlib.suppress(ImportError):
    from .conversation import *  # noqa: F403

with contextlib.suppress(ImportError):
    from .audit import *  # noqa: F403

with contextlib.suppress(ImportError):
    from .views import *  # noqa: F403
