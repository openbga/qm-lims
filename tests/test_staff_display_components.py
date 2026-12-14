"""Staff display formats leave navigation, typed data and recorded instants alone."""

from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import patch

from django.core.paginator import Paginator
from django.template import engines
from django.template.loader import render_to_string
from django.utils import timezone

from quality.role_dashboards import Queue
from tests.test_pagination import hidden, links, render


def test_one_local_day_supplies_the_weekday_date_and_iso_week(settings):
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    dateline = engines["django"].from_string("{% load ui %}{% dateline %}")
    instant = datetime(2024, 12, 29, 13, 0, tzinfo=UTC)
    # Already Monday, ISO week 1 of the next week year, in this laboratory.
    with (
        timezone.override("Pacific/Kiritimati"),
        patch.object(timezone, "now", return_value=instant) as now,
    ):
        html = dateline.render({"today": date(2000, 1, 1)})
    now.assert_called_once_with()
    assert '<time datetime="2024-12-30">Mon Dec 30, 2024</time>' in html
    assert "<span>Week 1</span>" in html


def test_pager_groups_only_visible_counts_and_page_numbers(settings):
    settings.DISPLAY_NUMBER_FORMAT = "grouped-point"
    found = Paginator(range(100000), 25).page(1234)
    found.page_prefix = "lots"
    query = "q=10000&state=open&state=held&page=1234&lots-page=1234&lots-per_page=25"
    html = render(query, lots=(found, "lots"))["lots"]
    assert "<strong>30,826–30,850</strong>" in html
    assert "<strong>100,000</strong> lots" in html
    assert "Page 1,234 of 4,000" in html
    assert hidden(html) == [("q", "10000"), ("state", "open"), ("state", "held"), ("page", "1234")]
    assert links(html) == [
        f"?q=10000&state=open&state=held&page=1234&lots-page={n}&lots-per_page=25"
        for n in (1, 1233, 1235, 4000)
    ]


def test_queue_formats_a_local_day_but_preserves_the_recorded_time(settings):
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    instant = datetime(2025, 1, 31, 19, 15, tzinfo=UTC)
    queue = Queue("SYN 1234", 1234, instant, url="/lots/?q=1234")
    template = "quality/includes/queue.html"
    with timezone.override("Asia/Kathmandu"):
        html = render_to_string(template, {"queue": queue})
        assert 'href="/lots/?q=1234">SYN 1234</a>' in html
        assert '<span class="vr-queue-count">1.234</span>' in html
        assert '<time datetime="2025-02-01T01:00:00+05:45">1 Feb 2025</time>' in html
        queue.oldest_format = "Y-m-d H:i T"
        html = render_to_string(template, {"queue": queue})
        assert '<time datetime="2025-02-01T01:00:00+05:45">2025-02-01 01:00 +0545</time>' in html
    assert queue.count == 1234 and queue.oldest == instant
    empty = render_to_string(template, {"queue": Queue("Empty", 0, empty="Nothing pending")})
    assert 'class="vr-queue-count" data-zero>0' in empty
    assert "Nothing pending" in empty and "<time" not in empty


def test_figure_labels_and_links_show_exact_values_without_changing_the_period_query(settings):
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    period = {"label": "Latest", "start": date(2026, 1, 2), "end": date(2026, 2, 3)}
    url = "/figures/?start=2026-01-02&end=2026-02-03"
    value = Decimal("1234.5000")
    rows = [
        {"label": "Median", "cells": [{"period": "Latest", "value": value, "url": url}]},
        {"label": "Other", "cells": [{"value": Decimal("0.00")}], "unit": "%"},
        {"label": "Unknown", "cells": [{"period": "Latest", "value": None, "url": url}]},
    ]
    html = render_to_string(
        "quality/includes/figure_comparison.html",
        {"heading_id": "results", "comparison": {"periods": [period], "measures": rows}},
    )
    assert "2 Jan 2026" in html and "3 Feb 2026" in html
    assert 'href="/figures/?start=2026-01-02&amp;end=2026-02-03"' in html
    assert 'aria-label="Median, Latest, 1.234,5000">1.234,5000</a>' in html
    assert "0,00%" in html
    assert 'aria-label="Unknown, Latest, No figure">No figure</a>' in html
    assert rows[0]["cells"][0]["value"] is value
