"""Approved criteria applied to separate sample units. No mean or rounding."""

import re
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError

SCHEMA = "oq.sample-units/1"
# A stored unit number is a PostgreSQL smallint, like an observation number.
MAX_UNITS = 32767


def _limit(text):
    if text is None:
        return None
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", text):
        raise ValidationError("Use a nonnegative decimal limit with at most eight decimal places.")
    return Decimal(text)


@dataclass(frozen=True)
class Plan:
    n: int
    c: int
    m: Decimal | None
    upper: Decimal | None
    outcomes: int

    @property
    def ceiling(self):
        return self.upper if self.upper is not None else self.m

    def text(self, unit, criterion=""):
        details = [f"n = {self.n}", f"c = {self.c}"]
        if self.m is None:
            details.extend([criterion, f"up to {self.c} positive"])
        else:
            details.append(f"m = {self.m} {unit}")
            if self.upper is not None:
                details.append(f"M = {self.upper} {unit}")
        details.append(f"{self.outcomes} outcomes")
        return " · ".join(details)

    def outcome(self, readings):
        """Also identify an irreversible failure of an unfinished set.

        For <X, follow the existing conservative comparison to an upper limit.
        The value is the stated bound, never an imputed zero.
        """
        if self.m is None:
            excess = sum(r.outcome == "present" for r in readings)
        else:
            if any(r.value > self.ceiling for r in readings):
                return "Unsatisfactory"
            excess = sum(r.value > self.m for r in readings)
        if excess > self.c:
            return "Unsatisfactory"
        if excess and self.outcomes == 3:
            return "Acceptable"
        return "Satisfactory"


def parse(data):
    if (
        not isinstance(data, dict)
        or set(data) != {"schema", "n", "c", "m", "M", "outcomes"}
        or data["schema"] != SCHEMA
    ):
        raise ValidationError("Unsupported sample-unit plan.")
    n, c, modes = data["n"], data["c"], data["outcomes"]
    if type(n) is not int or not 1 <= n <= MAX_UNITS:
        raise ValidationError(f"Use 1 to {MAX_UNITS} sample units.")
    if type(c) is not int or not 0 <= c <= n:
        raise ValidationError("The number allowed (c) must be between zero and n.")
    m, upper = _limit(data["m"]), _limit(data["M"])
    if type(modes) is not int or modes not in (2, 3):
        raise ValidationError("Choose two or three outcomes.")
    if modes == 3 and upper is None:
        raise ValidationError("Three outcomes require both limits m and M.")
    if upper is not None and (m is None or upper <= m):
        raise ValidationError("M must be greater than m.")
    if m is not None and upper is None and c:
        raise ValidationError("With one limit every unit must meet m. Set c to zero.")
    return Plan(n, c, m, upper, modes)


def validate(
    data, *, kind, expected, unit, lower, upper, inclusive, replicates, rounding, incompatible
):
    plan = parse(data)
    if incompatible or replicates != 1 or rounding is not None or not inclusive:
        raise ValidationError(
            "A sample-unit plan needs one determination per unit, inclusive limits, "
            "no rounding, no stages, no uncertainty rule and no per-container testing."
        )
    if kind == "qualitative":
        if expected != "absent" or plan.m is not None:
            raise ValidationError("A detection plan requires Absent and no numeric limits.")
    elif kind == "count" or kind == "numeric":
        from core.plate_counts import MPN_UNITS

        if kind == "numeric" and unit not in MPN_UNITS:
            raise ValidationError("A numeric sample-unit plan needs a most probable number unit.")
        if plan.m is None:
            raise ValidationError("A count or most probable number plan requires m.")
        if kind == "count" and any(x != x.to_integral_value() for x in (plan.m, plan.ceiling)):
            raise ValidationError("Count limits must be whole numbers.")
    else:
        raise ValidationError("Use a count, most probable number or detection test.")
    if lower is not None or upper != plan.ceiling:
        raise ValidationError("The line must carry only the sample-unit plan’s upper limit.")
    return plan
