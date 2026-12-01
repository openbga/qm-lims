"""Trend rules and trend alerts of monitoring results through the web: setting the rules on a
draft, the trend alert list and filters, the point and sample pages, investigating an alert and
the reminders, with refusals by role. Synthetic data."""

import pytest
from django.urls import reverse

from monitoring import services
from monitoring.models import CoveredTrend, Investigation, Limits, Reading

from .conftest import approve, log, make_point, read

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def login(client, user):
    client.force_login(user)
    return client


def ruled(people, code="SYN-TV-01"):
    """A point whose approved limits raise an alert at 2 excursions in a row, with a sample
    beyond the alert level followed by one beyond the action limit (the alert)."""
    point, limits = make_point(people, code=code, approved=False)
    limits.refresh_from_db()
    services.set_trend_rules(
        actor=people["author"],
        limits=limits,
        expected_revision=limits.revision,
        reason="Synthetic trend rules",
        trend_rules=["in_a_row"],
        row_count=2,
    )
    limits = approve(limits, people["approver"])
    first = log(people, point)
    read(people, first, {"viable-air": ("", "7")})
    second = log(people, point)
    read(people, second, {"viable-air": ("", "12")})
    return point, limits, first, second, Reading.objects.get(sample=second)


@pytest.mark.parametrize("role", ["analyst", "reviewer", "author", "admin", "auditor"])
def test_every_laboratory_role_reads_the_trend_alerts(client, people, plain_static, role):
    point, limits, first, second, reading = ruled(people)
    login(client, people[role])
    listed = client.get(reverse("monitoring:trend_list"))
    assert listed.status_code == 200
    assert second.identifier in listed.text
    assert "2 samples in a row with an excursion (the rule: 2)" in listed.text
    assert first.identifier in listed.text  # among the samples counted
    assert ("New investigation" in listed.text) == (role == "author")
    detail = client.get(reverse("monitoring:limits_detail", args=[limits.pk]))
    assert "2 samples in a row with an excursion" in detail.text
    point_page = client.get(reverse("monitoring:point_detail", args=[point.pk]))
    assert "Trend alerts not investigated" in point_page.text
    sample_page = client.get(reverse("monitoring:sample_detail", args=[second.pk]))
    assert "Trend alert" in sample_page.text
    assert ("Investigate excursions" in sample_page.text) == (role == "author")


def test_a_person_without_a_laboratory_role_reads_no_trend_alert(
    client, people, plain_static, django_user_model
):
    nobody = django_user_model.objects.create_user("synthetic_em_t_nobody", password="x-Syn-1")
    login(client, nobody)
    assert client.get(reverse("monitoring:trend_list")).status_code == 403


def test_the_trend_alert_filters(client, people, plain_static):
    point, limits, first, second, reading = ruled(people)
    login(client, people["auditor"])
    url = reverse("monitoring:trend_list")
    assert second.identifier in client.get(url + "?status=open").text
    assert second.identifier not in client.get(url + "?status=investigating").text
    assert second.identifier in client.get(url + f"?q={point.code}").text
    assert second.identifier not in client.get(url + "?q=SYN-NOWHERE").text
    assert second.identifier not in client.get(url + "?kind=water").text
    services.open_investigation(
        actor=people["quality3"], readings=[], alerts=[reading.pk], reason="Synthetic"
    )
    assert second.identifier in client.get(url + "?status=investigating").text
    assert second.identifier not in client.get(url + "?status=open").text
    filtered = client.get(reverse("monitoring:point_list") + "?status=trends")
    assert point.code not in filtered.text


def test_quality_sets_the_trend_rules_of_a_draft(client, people, plain_static):
    point, limits = make_point(people, approved=False)
    limits.refresh_from_db()
    url = reverse("monitoring:limits_trend", args=[limits.pk])
    for role in ("analyst", "reviewer", "admin", "auditor"):
        login(client, people[role])
        assert client.get(url).status_code == 403, role
    login(client, people["author"])
    page = client.get(url)
    assert page.status_code == 200 and "Set trend rules" in page.text
    detail = client.get(reverse("monitoring:limits_detail", args=[limits.pk]))
    assert "Set trend rules" in detail.text and "No trend rule" in detail.text
    # A rule chosen without its numbers is refused on the form.
    refused = client.post(
        url,
        {
            "expected_revision": limits.revision,
            "trend_rules": ["frequent"],
            "frequent_count": "3",
            "reason": "Synthetic",
        },
    )
    assert refused.status_code == 422 and "Needed for the rule" in refused.text
    response = client.post(
        url,
        {
            "expected_revision": limits.revision,
            "trend_rules": ["frequent", "repeated_action"],
            "frequent_count": "3",
            "frequent_days": "30",
            "action_count": "2",
            "action_days": "90",
            "reason": "Synthetic: monitoring procedure SOP-EM-9",
        },
    )
    assert response.status_code == 302
    limits.refresh_from_db()
    assert limits.trend_rules == ["frequent", "repeated_action"]
    assert limits.frequent_days == 30 and limits.action_count == 2
    # A stale page is refused.
    stale = client.post(
        url,
        {
            "expected_revision": limits.revision - 1,
            "trend_rules": ["drift"],
            "drift_count": "6",
            "reason": "Synthetic",
        },
    )
    assert stale.status_code == 422 and "Record changed" in stale.text
    approve_page = client.get(reverse("monitoring:limits_approve", args=[limits.pk]))
    assert "3 excursions or more within 30 days" in approve_page.text
    approved = approve(limits, people["approver"])
    response = client.get(url)
    assert response.status_code == 302 and response.url == reverse(
        "monitoring:limits_detail", args=[approved.pk]
    )
    point_page = client.get(reverse("monitoring:point_detail", args=[point.pk]))
    assert "2 excursions or more beyond the action limit within 90 days" in point_page.text


def test_quality_investigates_a_trend_alert_through_the_web(client, people, plain_static):
    point, limits, first, second, reading = ruled(people)
    login(client, people["author"])
    new = reverse("monitoring:investigation_new") + f"?point={point.pk}"
    page = client.get(new)
    assert page.status_code == 200
    assert "Trend alerts" in page.text and "2 samples in a row" in page.text
    excursions = [r.pk for r in services.open_excursions()]
    response = client.post(
        new,
        {"excursions": excursions[:1], "alerts": [reading.pk], "reason": "Synthetic trend"},
    )
    assert response.status_code == 302
    investigation = Investigation.objects.get()
    assert CoveredTrend.objects.get().investigation == investigation
    detail = client.get(reverse("monitoring:investigation_detail", args=[investigation.pk]))
    assert "Trend alerts covered" in detail.text and "2 samples in a row" in detail.text
    assert "Add excursions or alerts" in detail.text
    listed = client.get(reverse("monitoring:investigation_list"))
    assert investigation.identifier in listed.text
    # The rest is added while it is open; with nothing chosen the form says so.
    add = reverse("monitoring:investigation_excursions", args=[investigation.pk])
    investigation.refresh_from_db()
    empty = client.post(add, {"expected_revision": investigation.revision, "reason": "Synthetic"})
    assert empty.status_code == 422 and "Choose at least one" in empty.text
    response = client.post(
        add,
        {
            "expected_revision": investigation.revision,
            "excursions": excursions[1:],
            "reason": "Synthetic",
        },
    )
    assert response.status_code == 302
    assert investigation.covered.count() == 2
    response = client.get(add)
    assert response.status_code == 302  # nothing further to add
    conclude = client.get(reverse("monitoring:investigation_conclude", args=[investigation.pk]))
    assert "Trend alerts covered" in conclude.text


def test_a_reading_covered_as_a_trend_alert_offers_no_correction(client, people, plain_static):
    point, limits, first, second, reading = ruled(people)
    login(client, people["analyst2"])
    url = reverse("monitoring:sample_detail", args=[second.pk])
    correct = reverse("monitoring:reading_correct", args=[second.pk, reading.pk])
    assert correct in client.get(url).text
    services.open_investigation(
        actor=people["quality3"], readings=[], alerts=[reading.pk], reason="Synthetic"
    )
    assert correct not in client.get(url).text


def test_reminders_list_trend_alerts_not_investigated(client, people, plain_static):
    point, limits, first, second, reading = ruled(people)
    login(client, people["analyst"])
    url = reverse("planning:reminders") + "?kind=monitoring_trend"
    page = client.get(url)
    assert page.status_code == 200
    assert second.identifier in page.text and "Monitoring trend alert" in page.text
    assert "2 samples in a row with an excursion" in page.text
    services.open_investigation(
        actor=people["quality3"], readings=[], alerts=[reading.pk], reason="Synthetic"
    )
    assert second.identifier not in client.get(url).text


def test_no_trend_rule_no_alert(client, people, plain_static):
    point, limits = make_point(people)
    assert limits.state == Limits.State.APPROVED and limits.trend_rules == []
    for value in ("7", "8", "9"):
        sample = log(people, point)
        read(people, sample, {"viable-air": ("", value)})
    login(client, people["auditor"])
    page = client.get(reverse("monitoring:trend_list"))
    assert "No reading breaks a trend rule" in page.text
