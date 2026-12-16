"""List dates follow the active laboratory day. Due dates and signed evidence never shift."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

import pytest
from django.template import Context, Template
from django.test import override_settings
from django.urls import reverse
from django.utils import dateformat, timezone

from catalog.tests.conftest import people as people  # noqa: F401
from catalog.tests.factories import PIN, material, method_revision
from catalog.tests.test_proficiency import plan, ready, review
from core.audit import snapshot
from core.models import ElectronicSignature
from core.services import approve_rule, save_rule
from core.templatetags.ui import when
from suppliers.tests.test_suppliers import supplier


def day(value):
    return f'<time datetime="{value}">{dateformat.format(value, "j M Y")}</time>'


@override_settings(DISPLAY_DATE_FORMAT="day-month-year")
def test_local_calendar_day_projects_only_aware_instants():
    render = Template("{% load ui %}{{ value|local_calendar_day }}").render
    instant = datetime(2024, 3, 1, 0, 15, 9, 123456, tzinfo=UTC)
    with timezone.override("America/New_York"):
        assert render(Context({"value": instant})) == day(date(2024, 2, 29))
        assert render(Context({"value": instant.date()})) == day(date(2024, 3, 1))
        assert render(Context({"value": instant.isoformat()})) == instant.isoformat()
        assert render(Context({"value": instant.replace(tzinfo=None)})) == (
            "2024-03-01T00:15:09.123456"
        )
        assert render(Context({"value": "<SYN-1234>"})) == "&lt;SYN-1234&gt;"
        assert when(instant, "date") == '<time datetime="2024-02-29">2024-02-29</time>'
    with timezone.override("Pacific/Kiritimati"):
        assert render(Context({"value": instant})) == day(date(2024, 3, 1))


@pytest.mark.django_db
def test_created_days_on_filtered_materials_and_suppliers(client, people, settings):  # noqa: F811
    instant = datetime(2024, 3, 1, 0, 15, 9, 123456, tzinfo=UTC)
    with patch.object(timezone, "now", return_value=instant):
        stock = material(people["author"])
        company = supplier(people["author"])
    client.force_login(people["auditor"])
    with timezone.override("America/New_York"):
        for name, record in (("catalog:materials", stock), ("suppliers:list", company)):
            query = {"q": record.code, "sort": "-name"}
            settings.DISPLAY_DATE_FORMAT = "iso"
            plain = client.get(reverse(name), query)
            assert '<time datetime="2024-02-29">2024-02-29</time>' in plain.text
            settings.DISPLAY_DATE_FORMAT = "month-day-year"
            local = client.get(reverse(name), query)
            assert '<time datetime="2024-02-29">Feb 29, 2024</time>' in local.text
            assert local.context["query"] == record.code and local.context["sort"] == "-name"
            assert local.context["page_obj"][0].created_at == instant
            record.refresh_from_db()
            assert record.created_at == instant
        detail = client.get(reverse("suppliers:detail", args=[company.pk]))
        assert "2024-02-29T19:15:09.123456-05:00" in detail.text


@pytest.mark.django_db(transaction=True)
@override_settings(DISPLAY_DATE_FORMAT="day-month-year")
def test_methods_distinguish_review_time_from_due_day(client, people):  # noqa: F811
    instant = timezone.now().replace(hour=20, minute=30, second=7, microsecond=123456)
    today = instant.date() + timedelta(days=1)
    with timezone.override("Asia/Kathmandu"), patch.object(timezone, "now", return_value=instant):
        method = method_revision(people["author"]).method
        signed = review(people["approver"], ready(people, method))
        signature = ElectronicSignature.objects.get(meaning="reviewed")
        assert signature.signed_at == instant == signed.reviewed_at
        client.force_login(people["reviewer"])
        for due, prefix in [(today, "Next due"), (instant.date(), "Due")]:
            item = plan(people["author"], method, results_due=due, round_ref=f"SYN-{due}")
            listing = client.get(reverse("catalog:methods"), {"q": method.code})
            assert f"Reviewed {day(today)}" in listing.text
            assert f"{prefix} {day(due)}" in listing.text
            assert ("Results overdue" in listing.text) == (due < today)
            assert listing.context["page_obj"][0].pt_reviewed == instant
            assert listing.context["page_obj"][0].pt_next_due == due
            for name, pk in (
                ("catalog:method", method.pk),
                ("catalog:proficiency_detail", item.pk),
            ):
                assert day(due) in client.get(reverse(name, args=[pk])).text
        signature.refresh_from_db()
        assert signature.content == snapshot(signed) == signature.audit_event.after
        assert signature.content["review_content"]["results_due"] == signed.results_due.isoformat()


@pytest.mark.django_db(transaction=True)
@override_settings(DISPLAY_DATE_FORMAT="day-month-year")
def test_rule_list_shows_local_boundary_days_only(client, people):  # noqa: F811
    start = timezone.now().replace(hour=20, minute=30, second=7, microsecond=123456)
    start += timedelta(days=7)
    end = start + timedelta(days=21)
    actor = people["approver"]

    def draft(first, last=None):
        return save_rule(
            actor=people["author"],
            code="synthetic-dates",
            segment="device",
            policy={
                "required_tests": ["identity"],
                "review_meaning": "reviewed",
                "disposition_meaning": "approved",
            },
            effective_from=first,
            effective_until=last,
            reason="Synthetic schedule",
        )

    def approve(rule):
        return approve_rule(
            actor=actor, pin=PIN, rule=rule, expected_revision=rule.revision, reason="Checked"
        )

    client.force_login(actor)
    url = reverse("core:rules")
    with timezone.override("Asia/Kathmandu"):
        original = draft(start, end)
        boundary = start + timedelta(days=10)
        approval = client.get(reverse("core:rule_approve", args=[original.pk]))
        assert when(start) in approval.text and when(end) in approval.text
        first = approve(original)
        approved = snapshot(first)
        signature = ElectronicSignature.objects.get(meaning="approved")
        approve(draft(boundary, end))
        draft(end)
        first.refresh_from_db()
        assert first.superseded_from == boundary
        listed = client.get(url, {"status": "approved"})
        assert len(listed.context["revisions"]) == 2
        assert day(start.date() + timedelta(days=1)) in listed.text
        assert f"to {day(end.date() + timedelta(days=1))}" in listed.text
        assert f"Superseded by version 2 from {when(boundary)}" in listed.text
        # The approval column includes the full zone. Check the original instant
        # and the visible local minute independently of the selected day format.
        signed_at = timezone.localtime(signature.signed_at)
        stamp = when(signature.signed_at, "record")
        assert stamp in listed.text
        assert f'datetime="{signed_at.isoformat()}"' in stamp
        assert signed_at.strftime("%Y-%m-%d %H:%M") in stamp
        assert "UTC+05:45 · Asia/<wbr>Kathmandu" in stamp
        assert when(signature.signed_at) == (
            f'<time datetime="{signed_at.isoformat()}">{signed_at:%Y-%m-%d %H:%M} +0545</time>'
        )
        drafts = client.get(url, {"status": "draft"})
        assert f"from {day(end.date() + timedelta(days=1))}" in drafts.text
        assert 'type="datetime-local"' in drafts.text
        signature.refresh_from_db()
        assert signature.content == approved == signature.audit_event.after
        assert (first.effective_from, first.effective_until) == (start, end)
