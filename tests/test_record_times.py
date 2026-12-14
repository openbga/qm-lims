"""A laboratory's record times, including both occurrences of a repeated local hour."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

import pytest
from django.template import Context, Template
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.module_loading import import_string

from core.models import AuditEvent, ElectronicSignature
from core.templatetags.ui import when
from laboratory.tests.conftest import people as people  # noqa: F401
from laboratory.tests.helpers import accept_new_calibration, make_equipment
from reporting.templatetags.reporting_tags import stamp

EARLY = datetime(2026, 11, 1, 5, 30, 42, 123456, tzinfo=UTC)
LATE = EARLY + timedelta(hours=1)
ZONE = "America/New_York"


@pytest.mark.parametrize(
    ("zone", "source", "local", "shift"),
    [
        (ZONE, EARLY, "2026-11-01T01:30:42.123456", "-04:00"),
        (ZONE, LATE, "2026-11-01T01:30:42.123456", "-05:00"),
        (ZONE, "2026-03-08T06:59:59Z", "2026-03-08T01:59:59", "-05:00"),
        (ZONE, "2026-03-08T07:00:00Z", "2026-03-08T03:00:00", "-04:00"),
        ("Asia/Kathmandu", "2026-11-01T20:01:02+01:00", "2026-11-02T00:46:02", "+05:45"),
        ("Europe/London", "2026-12-31T23:59:00Z", "2026-12-31T23:59:00", "+00:00"),
    ],
)
def test_display_uses_the_offset_at_the_recorded_instant(zone, source, local, shift):
    with timezone.override(zone):
        for style, length in (("seconds", 19), ("record", 16)):
            html = when(source, style)
            assert f'datetime="{local}{shift}"' in html
            assert strip_tags(html) == f"{local[:length].replace('T', ' ')} UTC{shift} · {zone}"
        assert strip_tags(when(source, "date")) == local[:10]


@pytest.mark.parametrize(
    "form_path",
    [
        "catalog.forms.SpecificationForm",
        "catalog.forms.SpecificationRevisionForm",
        "catalog.forms.MethodForm",
        "catalog.forms.MethodRevisionForm",
        "sampling.forms.PlanForm",
        "sampling.forms.PlanRevisionForm",
    ],
)
def test_effective_period_labels_follow_the_picker_zone_after_import(form_path, settings):
    form_class = import_string(form_path)
    start = datetime(2026, 1, 13, 22, 15, tzinfo=UTC)
    end = start + timedelta(hours=2)
    settings.TIME_ZONE = "Asia/Kathmandu"
    for active, zone, first, last in (
        (None, "Asia/Kathmandu", "2026-01-14T04:00", "2026-01-14T06:00"),
        ("UTC", "UTC", "2026-01-13T22:15", "2026-01-14T00:15"),
    ):
        with timezone.override(active):
            form = form_class(initial={"effective_from": start, "effective_until": end})
            for name, label, value, instant in (
                ("effective_from", "Effective from", first, start),
                ("effective_until", "Effective until", last, end),
            ):
                field = form[name]
                html = field.as_field_group()
                assert f'for="{field.id_for_label}">{label} ({zone})' in html
                assert f'data-vr-time-zone="{zone}"' in html
                assert f'value="{value}"' in html
                assert field.field.clean(value) == instant


def test_default_utc_display_and_frozen_certificate_time():
    with timezone.override("UTC"):
        assert when(EARLY, "seconds") == (
            '<time datetime="2026-11-01T05:30:42.123456+00:00">2026-11-01 05:30:42 UTC</time>'
        )
        assert strip_tags(when(EARLY, "record")) == "2026-11-01 05:30 UTC"
        assert strip_tags(when(EARLY)) == "2026-11-01 05:30 UTC"
    with timezone.override(ZONE):
        assert stamp(EARLY.isoformat()) == "2026-11-01 05:30:42 UTC"
        assert strip_tags(when(EARLY)) == "2026-11-01 01:30 EDT"
        assert strip_tags(when(LATE)) == "2026-11-01 01:30 EST"


def test_long_zone_name_can_wrap_before_the_city_without_changing_the_text():
    zone = "America/Argentina/ComodRivadavia"
    with timezone.override(zone):
        html = when(EARLY, "seconds")
    assert "America/Argentina/<wbr>ComodRivadavia" in html
    assert strip_tags(html) == f"2026-11-01 02:30:42 UTC-03:00 · {zone}"


@pytest.mark.parametrize("fragment", ["decision", "replacement"])
def test_requirements_signature_keeps_minute_precision_and_exact_instant(fragment):
    signature = ElectronicSignature(signer_name="Synthetic Reviewer", signed_at=EARLY, revision=7)
    with timezone.override(ZONE):
        html = render_to_string(
            f"sampling/includes/{fragment}.html", {"assignment": {"signature": signature}}
        )
    assert 'datetime="2026-11-01T01:30:42.123456-04:00"' in html
    assert "01:30 UTC-04:00 · America/New_York" in strip_tags(html)


def test_calendar_days_and_values_without_a_zone_are_not_shifted_or_given_one():
    with timezone.override(ZONE):
        for day in (date(2026, 11, 1), "2026-11-01"):
            assert when(day, "seconds") == '<time datetime="2026-11-01">2026-11-01</time>'
        assert strip_tags(when("2026-11-01T01:30:42", "seconds")) == "2026-11-01 01:30:42"
        assert when(None) == when("") == "—"
        assert (
            Template('{% load ui %}{{ value|when:"seconds" }}').render(
                Context({"value": "<synthetic>"})
            )
            == "&lt;synthetic&gt;"
        )


def test_timeline_signature_history_and_footer_use_the_same_clock():
    signature = ElectronicSignature(
        signer_name="Synthetic Reviewer", signed_at=EARLY, revision=7, meaning="reviewed"
    )
    template = Template(
        "{% load ui %}{% signature_list signatures=signatures %}"
        '{% history_item title="Recorded" at=event %}'
        '{% record_foot identifier="SYN-ZONE" %}'
    )
    with timezone.override(ZONE), patch("django.template.defaulttags.datetime") as clock:
        clock.now.return_value = LATE.astimezone(timezone.get_current_timezone())
        html = template.render(Context({"signatures": [signature], "event": LATE}))
        clock.now.assert_called_once()
    assert 'data-signature-meaning="reviewed" data-signature-revision="7"' in html
    assert "Synthetic Reviewer" in html
    assert 'datetime="2026-11-01T01:30:42.123456-04:00"' in html
    assert html.count('datetime="2026-11-01T01:30:42.123456-05:00"') == 2
    text = strip_tags(html)
    assert "01:30:42 UTC-04:00 · America/New_York" in text
    assert text.count("01:30 UTC-05:00 · America/New_York") == 2


@pytest.mark.django_db(transaction=True)
def test_site_time_on_the_record_and_audit_does_not_change_evidence_or_csv(client, people):
    with patch.object(timezone, "now", return_value=EARLY - timedelta(days=1)):
        equipment = make_equipment(people, ready=False)
    for instant in (EARLY, LATE):
        with patch.object(timezone, "now", return_value=instant):
            accept_new_calibration(people, equipment)
    events = AuditEvent.objects.filter(object_type="laboratory.calibration").order_by("pk")
    signatures = ElectronicSignature.objects.filter(object_type="laboratory.calibration").order_by(
        "signed_at"
    )
    original_events = list(events.values())
    original_signatures = list(signatures.values())
    assert [s["signed_at"] for s in original_signatures] == [EARLY, LATE]
    client.force_login(people["auditor"])
    audit = reverse("core:audit")
    filters = {"object_type": "laboratory.calibration", "action": "signed.reviewed"}
    with timezone.override("UTC"):
        export = client.get(audit, {**filters, "export": "csv"})
        assert export["Content-Type"] == "text/csv"
        assert all(str(instant).encode() in export.content for instant in (EARLY, LATE))
    with timezone.override(ZONE):
        for response in (
            client.get(reverse("laboratory:equipment_detail", args=[equipment.pk])),
            client.get(audit, filters),
        ):
            assert response.status_code == 200
            text = strip_tags(response.content.decode())
            assert "01:30:42 UTC-04:00 · America/New_York" in text
            assert "01:30:42 UTC-05:00 · America/New_York" in text
        assert client.get(audit, {**filters, "export": "csv"}).content == export.content
    assert list(events.values()) == original_events
    assert list(signatures.values()) == original_signatures


@pytest.mark.django_db
def test_distinguish_repeated_hour_in_dashboard_and_sign_in_record(client, people):  # noqa: F811
    with patch.object(timezone, "now", return_value=EARLY):
        client.force_login(people["analyst"])
    client.force_login(people["admin"])
    with timezone.override(ZONE):
        response = client.get(reverse("accounts:user_detail", args=[people["analyst"].pk]))
        assert response.status_code == 200
        assert "2026-11-01 01:30 EDT" in strip_tags(response.content.decode())
        with patch("quality.role_dashboards.timezone") as source:
            source.now.return_value = LATE
            source.localdate.return_value = LATE.date()
            dashboard = client.get(reverse("quality:admin_dashboard"))
    assert dashboard.status_code == 200
    assert "Calculated 2026-11-01 01:30 EST" in strip_tags(dashboard.content.decode())


@pytest.mark.parametrize(("instant", "short"), [(EARLY, "EDT"), (LATE, "EST")])
def test_oldest_time_on_a_dashboard_queue_keeps_the_abbreviation_at_that_instant(instant, short):
    from quality.role_dashboards import Queue

    row = Queue("Pending", 1, instant, oldest_format="Y-m-d H:i T")
    with timezone.override(ZONE):
        result = render_to_string("quality/includes/queue.html", {"queue": row})
        local = timezone.localtime(instant)
        assert f'datetime="{local.isoformat()}"' in result
        assert f"Oldest 2026-11-01 01:30 {short}" in strip_tags(result)
    with timezone.override("UTC"):
        result = render_to_string("quality/includes/queue.html", {"queue": row})
        assert f"Oldest {instant:%Y-%m-%d %H:%M} UTC" in strip_tags(result)
