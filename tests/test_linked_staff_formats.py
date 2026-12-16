"""Linked staff pages agree on live values and keep entered and signed evidence intact."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import override_settings
from django.urls import reverse
from django.utils import dateformat, timezone

from catalog.tests.conftest import people as catalog_people  # noqa: F401
from catalog.tests.factories import method_revision
from catalog.tests.test_method_evidence import record
from catalog.tests.test_proficiency import plan
from core.models import AuditEvent, ElectronicSignature
from laboratory.models import ReagentLot, Requalification
from laboratory.tests.conftest import people as lab_people  # noqa: F401
from laboratory.tests.helpers import make_reagent
from laboratory.tests.test_prepared_solution_views import rows, solution_fields
from laboratory.tests.test_requalification import expired_lot
from laboratory.tests.test_requalification import record as request_requalification
from laboratory.tests.test_requalification_views import requalify_values, sign
from quality.dates import current_dates
from quality.services import current_receipt
from reporting.lot_record import export_lot_record
from reporting.services import preview
from stability.services import add_obligation
from tests import test_reassessment as reassessment
from tests.receipts import on_site_receipt
from tests.test_lot_dates import put
from tests.test_lot_receipt import approved_rules, receive, staff
from tests.test_lot_record_export import section, unpack

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def alternate_formats(settings):
    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"


def shown(day):
    return dateformat.format(day, "j M Y")


def calendar(day):
    return f'<time datetime="{day.isoformat()}">{shown(day)}</time>'


def test_audit_matching_count_agrees_with_footer_and_preserves_csv(client, lab_people):  # noqa: F811
    author = lab_people["analyst"]
    AuditEvent.objects.bulk_create(
        AuditEvent(
            actor=author,
            action="synthetic.count",
            object_type="synthetic.record",
            object_id=str(number),
            after={"reference": "SYN-1234.50"},
            reason="Synthetic display check",
        )
        for number in range(1, 1235)
    )
    client.force_login(lab_people["auditor"])
    url = reverse("core:audit")
    query = {"action": "synthetic.count"}
    with override_settings(DISPLAY_NUMBER_FORMAT="plain"):
        csv = client.get(url, {**query, "export": "csv"}).content
    response = client.get(url, query)
    html = response.content.decode()
    assert response.context["page"].paginator.count == 1234
    assert "1.234 matching events." in html and "of <strong>1.234</strong> audit events" in html
    assert "synthetic.record:1234" in html and "SYN-1234.50" in html
    assert "1 matching event." in client.get(url, {**query, "object_id": "1234"}).content.decode()
    assert b"SYN-1234.50" in csv and client.get(url, {**query, "export": "csv"}).content == csv


def test_overview_totals_match_queues_and_identifiers_stay_intact():
    queue = {"label": "SYN-1234", "count": 1234, "tone": "warning", "href": "/lots/?q=1234"}
    overview = render_to_string("ops/overview.html", {"queues": [queue, {**queue, "count": 0}]})
    dashboard = render_to_string("quality/includes/queue.html", {"queue": queue})
    assert ">1.234<" in overview and ">1.234<" in dashboard
    assert 'href="/lots/?q=1234">SYN-1234</a>' in overview
    assert '<td class="text-end">0</td>' in overview and "Clear" in overview
    assert queue["count"] == 1234


def test_calendar_filter_formats_only_typed_days_and_escapes_text():
    template = Template("{% load ui %}{{ value|calendar_day }}")
    instant = datetime(2026, 2, 1, 2, 3, 4, 123456, tzinfo=UTC)
    for value, expected in (
        (date(2024, 2, 29), '<time datetime="2024-02-29">29 Feb 2024</time>'),
        ("2024-02-29", "2024-02-29"),
        (instant, instant.isoformat()),
        ("<SYN-1234>", "&lt;SYN-1234&gt;"),
        (None, ""),
    ):
        assert template.render(Context({"value": value})) == expected


def test_correction_changes_only_the_displayed_date_in_force(client, django_user_model):
    people = staff(django_user_model)
    lot = receive(people, approved_rules(people), on_site_receipt(), number="SYN-1234")
    first = put(people, lot, retest_on=timezone.localdate() + timedelta(days=30))
    current = put(people, lot, expected=first.pk, retest_on=first.retest_on + timedelta(days=1))
    client.force_login(people["quality"])
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk]))
    html = detail.content.decode()
    assert calendar(current.retest_on) in html and calendar(first.retest_on) not in html
    assert detail.context["dates_history"][-1]["changes"] == [
        ("Retest date", first.retest_on.isoformat(), current.retest_on.isoformat())
    ]
    form = client.get(reverse("quality:lot_dates", args=[lot.pk])).content.decode()
    assert f'value="{current.retest_on}"' in form and f'name="current" value="{current.pk}"' in form


def test_lot_summary_follows_current_dates_but_keeps_the_date_at_release(client, django_user_model):
    world = reassessment.released_world(django_user_model)
    lot = world["lot"]
    receipt = current_receipt(lot)
    original = current_dates(lot)
    item = reassessment.reviewed(world, reassessment.begin(world))
    new_date = timezone.localdate() + timedelta(days=180)
    reassessment.conclude(world, item, reassessment.SUITABLE, new_date)
    obligation = add_obligation(
        actor=world["people"]["analyst"],
        lot=lot,
        anchor_kind="expiry",
        anchor_date=date(2024, 2, 29),
        offset_months=12,
        basis="SYN-1234, 2024-02-29",
        reason="Synthetic display check",
    )
    with override_settings(DISPLAY_DATE_FORMAT="iso", DISPLAY_NUMBER_FORMAT="plain"):
        snapshot = reassessment.lot_record(lot)
        certificate = preview(lot)
    client.force_login(world["people"]["reviewer"])
    listed = client.get(reverse("quality:lot_list")).content.decode()
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    linked = client.get(reverse("quality:reassessment_detail", args=[item.pk])).content.decode()
    for day in (receipt.received_on, original.expiry_on, new_date):
        assert calendar(day) in listed and calendar(day) in detail
    assert f"Received <strong>{calendar(receipt.received_on)}</strong>" in detail
    assert f"{calendar(receipt.received_on)}<small>by " in detail
    assert f"sampled {calendar(item.sampled_on)}" in detail and calendar(item.sampled_on) in linked
    assert detail.count(calendar(new_date)) == 2 and calendar(new_date) in linked
    assert (
        calendar(obligation.anchor_date) in detail and calendar(obligation.retain_until) in detail
    )
    assert "SYN-1234, 2024-02-29" in detail
    frozen = original.retest_on.isoformat()
    assert f'the release froze <time datetime="{frozen}">{frozen}</time>' in detail
    assert reassessment.lot_record(lot) == snapshot and preview(lot) == certificate

    package = export_lot_record(
        actor=world["people"]["approver"], lot_pk=lot.pk, purpose="Synthetic calendar check"
    )
    _, _, members = unpack(package)
    exported = json.loads(members["record.json"])
    for key, field, day in (
        ("receipts", "received_on", receipt.received_on),
        ("dates", "retest_on", original.retest_on),
        ("reassessments", "sampled_on", item.sampled_on),
        ("reassessments", "retest_on", new_date),
        ("retention", "anchor_date", obligation.anchor_date),
    ):
        assert section(exported, key)["records"][0]["fields"][field] == day.isoformat()
    assert all(check["outcome"] == "intact" for check in exported["checks"])


def test_method_dates_match_the_linked_pages_and_keep_external_references(
    client,
    catalog_people,  # noqa: F811
):
    method = method_revision(catalog_people["author"]).method
    completed = record(catalog_people["analyst"], method)
    planned = plan(catalog_people["author"], method, round_ref="SYN-2026-12-14-1234")
    client.force_login(catalog_people["analyst"])
    response = client.get(reverse("catalog:method", args=[method.pk]))
    html = response.content.decode()
    assert "SYN-2026-12-14-1234" in html
    for name, item, day in (
        ("catalog:evidence_detail", completed, completed.completed_on),
        ("catalog:proficiency_detail", planned, planned.results_due),
    ):
        url = reverse(name, args=[item.pk])
        assert f'href="{url}"' in html
        assert calendar(day) in html and calendar(day) in client.get(url).content.decode()
    summary = render_to_string(
        "catalog/method_detail.html",
        {"method": method, "participations": [planned], "participation_total": 1234},
    )
    assert "Showing the latest 1 of 1.234." in summary


def test_stock_messages_show_the_record_day_and_keep_the_original_inputs(
    client,
    lab_people,  # noqa: F811
):
    lot = make_reagent(lab_people, "SYN-1234", in_use_days=10)
    client.force_login(lab_people["analyst"])
    url = reverse("laboratory:reagent_open", args=[lot.pk])
    today = timezone.localdate()
    assert f'value="{today}"' in client.get(url).content.decode()
    opened = client.post(
        url,
        {"opened_on": today.isoformat(), "expected_revision": lot.revision, "note": "SYN-1234"},
        follow=True,
    )
    lot.refresh_from_db()
    assert opened.status_code == 200 and lot.opened_on == today
    assert f"Opening recorded; last day of use {shown(lot.last_use_on)}." in opened.content.decode()
    response = client.post(
        reverse("laboratory:reagent_prepare"),
        solution_fields(preparation_note="Synthetic record") | rows((lot, "1", "g")),
        follow=True,
    )
    assert response.status_code == 200 and response.redirect_chain
    prepared = ReagentLot.objects.get(identifier="MP-WEB")
    assert f"Solution recorded, last day of use {shown(prepared.last_use_on)}" in (
        response.content.decode()
    )


def test_requalification_notice_changes_only_the_staff_message(
    client,
    lab_people,  # noqa: F811
):
    lot = expired_lot(lab_people)
    client.force_login(lab_people["analyst"])
    url = reverse("laboratory:reagent_requalify", args=[lot.pk])
    assert f"its expiry date is {lot.expiry_date}" in client.get(url).content.decode()
    data = requalify_values(lot, evidence="SYN-1234, original date 2026-01-05")
    pending = client.post(url, data, follow=True).content.decode()
    item = Requalification.objects.get(lot=lot)
    target = shown(item.new_last_use_on)
    assert f"Requalification to {target} recorded" in pending
    assert f"A requalification to {target}, recorded by" in pending
    assert f"last day of use stays {shown(lot.last_use_on)}" in pending
    approver = lab_people["quality"]
    client.force_login(approver)
    approval = reverse("laboratory:requalification_approve", args=[item.pk])
    signing = client.get(approval).content.decode()
    assert str(item.new_last_use_on) in signing and target not in signing
    assert data["evidence"] in signing
    result = sign(client, item, approver)
    assert result.status_code == 302
    signature = ElectronicSignature.objects.get(object_type="laboratory.requalification")
    assert signature.content["new_last_use_on"] == item.new_last_use_on.isoformat()
    detail = client.get(result.url).content.decode()
    assert f"Requalification approved; last day of use {target}." in detail
    assert f"the last day of use was {lot.last_use_on}" in detail and data["evidence"] in detail


def test_lapsed_proposal_shows_the_day_but_cannot_be_approved(
    client,
    lab_people,  # noqa: F811
    monkeypatch,
):
    lot = expired_lot(lab_people)
    pending = request_requalification(lab_people, lot, days=0, evidence="SYN-1234")
    tomorrow = pending.new_last_use_on + timedelta(days=1)
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: tomorrow)
    client.force_login(lab_people["quality"])
    detail = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert f"A requalification to {shown(pending.new_last_use_on)}, recorded by" in detail
    assert "cannot be approved" in detail
    assert reverse("laboratory:requalification_withdraw", args=[pending.pk]) in detail
    approve = reverse("laboratory:requalification_approve", args=[pending.pk])
    assert approve not in detail and client.get(approve).status_code == 403
