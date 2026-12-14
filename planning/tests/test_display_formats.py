"""Planning display choices apply only after the typed calendar and measurement work."""

from datetime import date, datetime
from decimal import Decimal, localcontext

import pytest
from django.core.checks import run_checks
from django.core.exceptions import ImproperlyConfigured
from django.template import Context, Template

from planning.display import display_day, display_number


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        ("iso", "2026-03-04"),
        ("day-month-year", "4 Mar 2026"),
        ("month-day-year", "Mar 4, 2026"),
    ],
)
def test_calendar_days_use_named_months_or_iso_without_converting_time(settings, setting, expected):
    settings.DISPLAY_DATE_FORMAT = setting
    settings.TIME_ZONE = "Asia/Kathmandu"
    assert display_day(date(2026, 3, 4)) == expected
    assert display_day(date(42, 3, 4)) == expected.replace("2026", "0042")
    for value in (None, "", "2026-03-04", datetime(2026, 3, 4, 23, 10)):
        assert display_day(value) is value


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        ("plain", ("0", "-1234567", "1234.5000", "-0.0000", "0.0000000000000000000000001")),
        (
            "grouped-point",
            ("0", "-1,234,567", "1,234.5000", "-0.0000", "0.0000000000000000000000001"),
        ),
        (
            "grouped-comma",
            ("0", "-1.234.567", "1.234,5000", "-0,0000", "0,0000000000000000000000001"),
        ),
    ],
)
def test_exact_scale_sign_and_zero_survive_number_display(settings, setting, expected):
    settings.DISPLAY_NUMBER_FORMAT = setting
    values = (0, -1234567, Decimal("1234.5000"), Decimal("-0.0000"), Decimal("1e-25"))
    assert tuple(map(display_number, values)) == expected
    for value in (None, True, False, "", "1234.5000", 1234.5, Decimal("NaN"), Decimal("-Infinity")):
        assert display_number(value) is value


def test_the_filters_leave_text_escaped_and_identifiers_alone(settings):
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    template = Template(
        "{% load planning_display %}"
        "{{ number|display_number }} {{ day|display_day }} {{ text|display_number }}"
    )
    output = template.render(Context({"number": "10000.00", "day": "<date>", "text": "<result>"}))
    assert output == "10000.00 &lt;date&gt; &lt;result&gt;"


def test_invalid_display_choices_are_reported_separately(settings):
    settings.DISPLAY_DATE_FORMAT = "d/m/y"
    settings.DISPLAY_NUMBER_FORMAT = ""
    issues = {item.id: item.msg for item in run_checks() if item.id.startswith("planning.")}
    assert "DISPLAY_DATE_FORMAT" in issues["planning.E001"]
    assert "DISPLAY_NUMBER_FORMAT" in issues["planning.E002"]
    with pytest.raises(ImproperlyConfigured, match="DISPLAY_DATE_FORMAT"):
        display_day(date.today())
    with pytest.raises(ImproperlyConfigured, match="DISPLAY_NUMBER_FORMAT"):
        display_number(1)


def test_a_long_decimal_keeps_every_digit_independent_of_calculation_precision(settings):
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    number = Decimal("-123456789012345678901234567890.5000")
    with localcontext() as context:
        context.prec = 3
        assert display_number(number) == "-123.456.789.012.345.678.901.234.567.890,5000"
