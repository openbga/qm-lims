"""Opt-in formats for typed values on staff pages. Keep input and evidence formats separate."""

from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import dateformat, numberformat, timezone
from django.utils.html import format_html

DATE_FORMATS = {
    "iso": "Y-m-d",
    "day-month-year": "j M Y",
    "month-day-year": "M j, Y",
}
NUMBER_FORMATS = {
    "plain": (".", ""),
    "grouped-point": (".", ","),
    "grouped-comma": (",", "."),
}


def choice(setting, formats):
    try:
        return formats[getattr(settings, setting)]
    except (KeyError, TypeError) as exc:
        raise ImproperlyConfigured(f"{setting} must be one of {', '.join(formats)}.") from exc


def display_day(value):
    """A calendar date already calculated in the laboratory's time zone, never an instant."""
    if not isinstance(value, date) or isinstance(value, datetime):
        return value
    return dateformat.format(value, choice("DISPLAY_DATE_FORMAT", DATE_FORMATS))


def display_period(start, last):
    """Plain staff text for an inclusive date range. Show a single day just once."""
    if start == last:
        return display_day(start)
    return f"{display_day(start)} to {display_day(last)}"


def calendar_day(value):
    """An optional date in a read-only staff cell. Never parse recorded text or drop a time."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    if not isinstance(value, date):
        return value
    return format_html('<time datetime="{}">{}</time>', value.isoformat(), display_day(value))


def local_calendar_day(value):
    """For staff columns that show only the local day of an instant, never a timestamp."""
    if isinstance(value, datetime) and timezone.is_aware(value):
        value = timezone.localdate(value)
    return calendar_day(value)


def display_number(value):
    """Counts and exact measurements only. Keep the decimal's sign and every place."""
    if type(value) is not int and not (isinstance(value, Decimal) and value.is_finite()):
        return value
    point, separator = choice("DISPLAY_NUMBER_FORMAT", NUMBER_FORMATS)
    return numberformat.format(
        value,
        decimal_sep=point,
        grouping=3,
        thousand_sep=separator,
        force_grouping=bool(separator),
        use_l10n=False,
    )
