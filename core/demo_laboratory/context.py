"""What every part of the demonstration laboratory shares: its people, their PINs and the day.

The demonstration laboratory is synthetic work at every step of the QC flow, created through the
application's public services by the demonstration accounts, each acting within its role and
never on a record it authored. Dates are relative to the day of the seed, so that some work is
overdue, some due today and some due later on every day the demonstration runs.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.utils import timezone

REASON = "Synthetic demonstration record"
PREFIX = "SYNTHETIC-"
# The first lot the seed makes, and the reference of the finding its last step records: the
# laboratory is complete when both exist.
FIRST_LOT = f"{PREFIX}LOT-0001"
LAST_FINDING = f"{PREFIX}CAPA-001"


def demo_supplier():
    """The register's first synthetic supplier, which seed_demo creates."""
    from core.management.commands.seed_demo import SUPPLIERS
    from suppliers.models import Supplier

    return Supplier.objects.get(code=SUPPLIERS[0][0])


@dataclass
class Context:
    """The seed's state, passed to each part in turn.

    ``people`` maps "admin", "analyst", "reviewer", "quality", "config_author" and "auditor" to
    the demo_<key> accounts. ``pins`` maps the same keys to their signature PINs; it is never
    shown, logged or stored.
    """

    people: dict
    pins: dict = field(repr=False)
    now: datetime = field(default_factory=timezone.now)
    write: Callable[[str], None] = print
    # Filled by the configuration step: approved rule sets by segment, materials by code.
    rules: dict = field(default_factory=dict)
    materials: dict = field(default_factory=dict)

    @property
    def today(self) -> date:
        return timezone.localdate(self.now)

    def day(self, offset: int) -> date:
        """The day ``offset`` days from the seed's day (negative: before it)."""
        return self.today + timedelta(days=offset)

    def at(self, **delta) -> datetime:
        """A moment relative to the seed's time, for example ``at(hours=-20)``."""
        return self.now + timedelta(**delta)

    def pin(self, who: str) -> str:
        return self.pins[who]

    def reason(self, text: str) -> str:
        return f"{REASON}: {text}"

    def number(self, text: str) -> str:
        """An identifier that reads as synthetic."""
        return f"{PREFIX}{text}"
