"""Localized change dates, month headings and counts leave the canonical catalogue alone."""

from dataclasses import replace
from datetime import date

import pytest
from django.urls import reverse

from core.models import UserPreference
from whatsnew import catalogue, entries

from .test_views import person, topbar_button  # noqa: F401


@pytest.mark.django_db
def test_visible_groups_and_unread_totals_keep_the_same_entry_ids(
    client,
    person,  # noqa: F811
    settings,
    monkeypatch,
):
    first = entries.Entry(
        "2026-01-01-first", date(2026, 1, 1), "added", "high", "First", "SYN-1234", pr=1234
    )
    data = [first]
    monkeypatch.setattr(catalogue, "load", lambda: (data, ()))
    reader = person("synthetic-reader")
    client.force_login(reader)
    topbar_button(client)
    for day in (date(2026, 2, 2), date(2026, 3, 3), date(2026, 4, 4)):
        data.append(replace(first, id=f"{day}-early", date=day))
    data += [
        replace(first, id=f"2026-04-30-change-{i:04d}", date=date(2026, 4, 30)) for i in range(1000)
    ]
    data = entries.ordered(data)
    canonical = entries.render_changelog(data)
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    button = topbar_button(client)
    assert button.count("1.003 new changes") == 2 and ">99+</span>" in button
    html = client.get(reverse("whatsnew:index")).content.decode()
    assert "1.003 changes are new" in html and "April 2026 (1.001)" in html
    assert "Apr 4, 2026 to Apr 30, 2026" in html and 'href="#2026-04"' in html
    assert "Mar 3, 2026 to" not in html
    assert '<time datetime="2026-04-30">Apr 30, 2026</time>' in html
    assert "Pull request #1234" in html and "SYN-1234" in html
    assert 'data-whatsnew-entry="2026-04-30-change-0999"' in html
    seen = UserPreference.objects.get(user=reader, key=catalogue.SEEN_KEY)
    assert seen.value == "2026-04-30-change-0999"
    assert "new changes" not in topbar_button(client)
    assert "2026-04-04 to 2026-04-30" in canonical
    assert entries.render_changelog(data) == canonical
