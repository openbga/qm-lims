"""Using the dated notebook plans should not change their evidence or create tests."""

from datetime import date

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from analytical.models import AnalyticalTest
from core.models import AuditEvent, ElectronicSignature
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets.tests.test_records import url
from worksheets.tests.test_services import add, sign, start

pytestmark = pytest.mark.django_db(transaction=True)
DAY = date(2032, 2, 29)


def planned(sheet, number, plan, **changes):
    sheet.refresh_from_db()
    return add(sheet, number, **{"planned_date": DAY, "plan_reference": plan, **changes})


def plans(client, **filters):
    page = client.get(url("plans"), filters)
    assert page.status_code == 200
    return page


def ids(page):
    return [row.pk for row in page.context["page_obj"]]


def test_plans_link_to_each_exact_current_note_and_preserve_history(integrated, client):
    sheet = start(integrated)
    removed = planned(sheet, 1, "OLD-1")
    original = planned(sheet, 2, "OLD-2")
    other = planned(sheet, 3, "DUAL  7", planned_date=date(2032, 3, 1))
    planned(sheet, 1, "", planned_date=None, replaces=removed.pk, correction_reason="No date")
    first = planned(
        sheet,
        2,
        "DUAL 7",
        replaces=original.pk,
        correction_reason="Corrected plan",
        archive_record_id="SYN-BOX-8",
        source_register="Synthetic register",
        record_revision="R3",
    )
    sheet.refresh_from_db()
    submitted = sign(sheet, "submit")
    reader = integrated["people"]["reviewer"]
    client.force_login(reader)
    before = (AuditEvent.objects.count(), ElectronicSignature.objects.count())
    result = plans(client)
    assert ids(result) == [first.pk, other.pk]
    content = result.content.decode()
    assert "OLD-" not in content
    assert "DUAL  7" in content and "DUAL 7" in content
    assert "Awaiting review" in content
    for row in (first, other):
        assert f"{url('detail', sheet)}#entry-{row.pk}" in content
    assert ids(plans(client, q="box-8")) == [first.pk]
    assert ids(plans(client, q="SYNTHETIC REGISTER")) == [first.pk]
    assert ids(plans(client, q=sheet.identifier.lower())) == [first.pk, other.pk]
    assert ids(plans(client, q="dual", sort="-planned")) == [other.pk, first.pk]
    # Save and restore the sort just as a user can by choosing the heading again.
    assert ids(plans(client)) == [other.pk, first.pk]
    assert ids(plans(client, sort="planned")) == [first.pk, other.pk]
    assert ids(plans(client, status="reviewed")) == []
    assert ids(plans(client, start=DAY, end=DAY)) == [first.pk]
    assert ids(plans(client, start="2032-03-01")) == [other.pk]
    assert ids(plans(client, end="2032-02-28")) == []
    assert not AnalyticalTest.objects.exists()
    assert before == (AuditEvent.objects.count(), ElectronicSignature.objects.count())
    detail = client.get(url("detail", sheet)).content.decode()
    for row in (first, other, original, removed):
        assert f'id="entry-{row.pk}"' in detail
    returned = sign(submitted, "return", reader)
    assert ids(plans(client, status="returned")) == [first.pk, other.pk]
    sign(returned, "cancel")
    assert ids(plans(client, status="cancelled")) == [first.pk, other.pk]
    assert "Cancelled" in plans(client).content.decode()


def test_planned_dates_filter_together_and_an_invalid_pair_is_visible(integrated, client):
    sheet = start(integrated)
    row = planned(sheet, 1, "PLAN-7", planned_date=DAY)
    client.force_login(integrated["people"]["author"])
    for filters in (
        {"start": "2032-03-01", "end": DAY},
        {"start": "2032-02-30"},
        {"status": "unknown"},
        {"q": "A" * 121},
    ):
        bad = plans(client, **{"q": "absent", **filters})
        assert bad.context["filter_form"].errors
        assert "These filters cannot be applied" in bad.content.decode()
        assert ids(bad) == [row.pk]
    assert ids(plans(client, q="plan-7", start=DAY, end=DAY, status="open")) == [row.pk]


def test_plans_are_read_only_in_every_staff_role(integrated, client, django_user_model):
    sheet = start(integrated)
    row = planned(sheet, 1, "SYN-READ")
    path = reverse("worksheets:plans")
    assert client.get(path).status_code == 302
    visitor = django_user_model.objects.create_user("synthetic_visitor")
    client.force_login(visitor)
    assert client.get(path).status_code == 403
    for role in ("analyst", "reviewer", "quality", "admin", "auditor"):
        visitor.groups.set([Group.objects.get_or_create(name=role)[0]])
        assert ids(plans(client)) == [row.pk]
        assert client.post(path, {}).status_code == 405


def test_plans_keep_equal_dates_stable_across_pages_with_bounded_queries(integrated, client):
    client.force_login(integrated["people"]["analyst"])
    sheet = start(integrated)
    first = planned(sheet, 1, "SYN-001")
    plans(client)
    with CaptureQueriesContext(connection) as one:
        assert ids(plans(client)) == [first.pk]
    rows = [first] + [planned(sheet, i, f"SYN-{i:03d}") for i in range(2, 27)]
    with CaptureQueriesContext(connection) as many:
        page = plans(client)
        assert ids(page) == [row.pk for row in rows[:25]]
    assert len(many) == len(one)
    assert ids(plans(client, page=2)) == [rows[25].pk]
    assert ids(plans(client, sort="-reference", page=2)) == [first.pk]


@override_settings(DISPLAY_DATE_FORMAT="day-month-year")
def test_worksheet_plan_display_keeps_filter_entry_and_signed_dates_in_iso(integrated, client):
    sheet = start(integrated)
    row = planned(sheet, 1, "SYN-LEAP")
    sheet.refresh_from_db()
    client.force_login(sheet.created_by)
    calendar = '<time datetime="2032-02-29">29 Feb 2032</time>'
    listed = plans(client, start=DAY, end=DAY)
    assert ids(listed) == [row.pk]
    for name in ("start", "end"):
        field = listed.context["filter_form"][name]
        assert field.value() == "2032-02-29"
        assert 'value="2032-02-29"' in str(field)
    assert calendar in listed.content.decode()
    assert calendar in client.get(url("detail", sheet)).content.decode()
    correction = client.get(url("correct", sheet, row)).content.decode()
    assert 'value="2032-02-29"' in correction
    summary = client.get(url("submit", sheet)).content.decode()
    assert "2032-02-29" in summary and "29 Feb 2032" not in summary
    submitted = sign(sheet, "submit")
    assert submitted.submission["entries"][0]["planned_date"] == DAY.isoformat()
    client.force_login(integrated["people"]["reviewer"])
    assert calendar in client.get(url("detail", submitted)).content.decode()
    review = client.get(url("review", submitted)).content.decode()
    assert "2032-02-29" in review and "29 Feb 2032" not in review
