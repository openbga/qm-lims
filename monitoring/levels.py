"""How a reading stands against the alert level and action limit of its line, exactly.

A limit is met only when the reading shows it is: a plain value or a value reported as less
than v meets "not more than L" when v <= L, a value reported as more than v never does; and the
other way round for "not less than L". A value on the limit meets it, since a limit is exceeded
only beyond it. What a reading does not show to be met counts as beyond, so an uncertain result
is looked into rather than passed.
"""

from decimal import Decimal

from .models import Direction, Level

LESS, MORE = "<", ">"


def meets(direction, limit, qualifier, value):
    value, limit = Decimal(value), Decimal(limit)
    if direction == Direction.MAX:
        return qualifier != MORE and value <= limit
    return qualifier != LESS and value >= limit


def level_of(line, qualifier, value):
    """The excursion a reading of ``line`` is: Level.ACTION, Level.ALERT or Level.WITHIN."""
    if not meets(line.direction, line.action, qualifier, value):
        return Level.ACTION
    if line.alert is not None and not meets(line.direction, line.alert, qualifier, value):
        return Level.ALERT
    return Level.WITHIN
