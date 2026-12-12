"""The sample holding time of a method version: the longest time from sampling to the start of
testing, and the condition the sample is kept at until then.

Shared by the catalog, which checks it on a draft method version and freezes it with the approved
content, and by testing, which shows each test's deadline and holds the review of a test started
after it.

The laboratory states the holding time from its own validated method or the method's source; the
software sets none and evaluates none. It is frozen as the method's ``holding_time``:
``{"hours": <whole number>, "condition": <text, may be empty>}``, from 1 hour to 365 days. Days
are whole periods of 24 hours. Choices of this product, not of the sources: the time runs from the
sampling time recorded for the sample (for a record that keeps only the day the sample was taken,
from the start of that day), and testing starts when an analyst records that it started or, at
the latest, when the first replicate or plate set of the test is recorded.
"""

from dataclasses import dataclass
from datetime import timedelta

MAX_HOURS = 365 * 24
MAX_CONDITION = 120
KEYS = frozenset({"hours", "condition"})
HOURS, DAYS = "hours", "days"
UNITS = {HOURS: 1, DAYS: 24}
UNIT_CHOICES = [(HOURS, "Hours"), (DAYS, "Days")]


class HoldingTimeError(ValueError):
    """A holding time this product cannot apply."""


def duration_text(hours):
    """The holding time in words: whole days when it is a whole number of days, e.g. "2 days",
    "36 hours", "1 hour"."""
    if hours % 24 == 0:
        days = hours // 24
        return f"{days} day{'' if days == 1 else 's'}"
    return f"{hours} hour{'' if hours == 1 else 's'}"


def lateness_text(delta):
    """How late, in words, rounded up to the minute: "3 h 05 min", "2 days 4 h", "15 min"."""
    minutes = -(-int(delta.total_seconds()) // 60)
    days, rest = divmod(minutes, 24 * 60)
    hours, minutes = divmod(rest, 60)
    if days:
        return f"{days} day{'' if days == 1 else 's'} {hours} h"
    if hours:
        return f"{hours} h {minutes:02d} min"
    return f"{max(minutes, 1)} min"


@dataclass(frozen=True)
class HoldingTime:
    hours: int
    condition: str

    @property
    def duration(self):
        return timedelta(hours=self.hours)

    @property
    def text(self):
        return duration_text(self.hours)

    @property
    def sentence(self):
        """E.g. "Start testing within 24 hours of sampling; held at 2-8 °C"."""
        words = f"Start testing within {self.text} of sampling"
        return f"{words}; held at {self.condition}" if self.condition else words

    def content(self):
        return {"hours": self.hours, "condition": self.condition}

    def form_initial(self):
        """The amount, unit and condition a form shows for it."""
        if self.hours % 24 == 0:
            amount, unit = self.hours // 24, DAYS
        else:
            amount, unit = self.hours, HOURS
        return {"holding_amount": amount, "holding_unit": unit, "holding_condition": self.condition}


def make(hours, condition=""):
    """A holding time from its hours and condition, checked; None when ``hours`` is None and no
    condition is given."""
    condition = condition or ""
    if not isinstance(condition, str):
        raise HoldingTimeError("The condition the sample is held at must be text.")
    if hours is None:
        if condition.strip():
            raise HoldingTimeError("Enter the holding time the condition applies to.")
        return None
    if not isinstance(hours, int) or isinstance(hours, bool):
        raise HoldingTimeError("The holding time is a whole number of hours.")
    if not 1 <= hours <= MAX_HOURS:
        raise HoldingTimeError(
            f"The holding time is from 1 hour to {MAX_HOURS // 24} days ({MAX_HOURS} hours)."
        )
    if len(condition) > MAX_CONDITION or condition != condition.strip():
        raise HoldingTimeError(
            f"The condition the sample is held at is at most {MAX_CONDITION} characters, "
            "without leading or trailing spaces."
        )
    return HoldingTime(hours, condition)


def from_amount(amount, unit, condition=""):
    """A holding time entered as an amount of hours or days."""
    if amount is None:
        return make(None, condition)
    if unit not in UNITS:
        raise HoldingTimeError("Choose hours or days.")
    return make(amount * UNITS[unit], condition)


def parse(data):
    """A frozen ``holding_time`` (None when the method states none), or HoldingTimeError."""
    if data is None:
        return None
    if not isinstance(data, dict) or set(data) != KEYS:
        raise HoldingTimeError(
            "A holding time states its hours and the condition, and nothing else."
        )
    holding = make(data["hours"], data["condition"])
    if holding is None:
        raise HoldingTimeError("A holding time states its hours.")
    return holding
