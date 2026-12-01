"""Pages of trend charts of stability results: creating a chart from a study, drafting and
approving its rules, the drawing over months on stability, the alerts on the chart, the study,
the pull and the reminders, and evaluating them through the web forms. Synthetic data."""

from decimal import Decimal

import pytest
from django.urls import reverse

from trending.models import Chart, Evaluation, Limits
from trending.series import series_of

from .studies import PIN, chart_of, drafted, history, ruled
from .test_stability_charts import outlier

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def fixture_requirement_provider(settings):
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "analytical.fixtures.FixtureProvider"


@pytest.fixture(autouse=True)
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def studied(people):
    studies, config = history(people)
    return {"people": people, "studies": studies, "config": config}


@pytest.fixture
def alerted(studied):
    """A chart of the long-term assay with rules approved at 95 % and a fourth study whose
    result at 9 months raised an alert."""
    chart = ruled(studied["people"], studied["studies"][0], confidence=95)
    study, tests = outlier(studied)
    return {**studied, "chart": chart, "study": study, "tests": tests}


def login(client, user):
    client.force_login(user)
    return client


def test_quality_creates_a_chart_from_a_study_page(client, studied):
    people, study = studied["people"], studied["studies"][0]
    url = reverse("trending:stability_chart_new", args=[study.pk])
    login(client, people["analyst"])
    assert client.get(url).status_code == 403
    page = client.get(reverse("stability:study_detail", args=[study.pk]))
    assert "Trend charts" in page.text and ">Trend chart<" not in page.text
    login(client, people["quality"])
    page = client.get(reverse("stability:study_detail", args=[study.pk]))
    assert url in page.text and "No trend chart follows the studies" in page.text
    form = client.get(url)
    assert form.status_code == 200 and "Storage condition" in form.text
    assert "assay · Assay (%)" in form.text
    refused = client.post(url, {"condition": "Long-term", "test_code": "assay", "reason": ""})
    assert refused.status_code == 422 and not Chart.objects.exists()
    done = client.post(
        url, {"condition": "Long-term", "test_code": "assay", "reason": "Follow the assay"}
    )
    chart = Chart.objects.get()
    assert done.status_code == 302 and done.url == reverse("trending:chart_detail", args=[chart.pk])
    page = client.get(done.url)
    assert page.status_code == 200 and "Draft rules" in page.text
    assert "No approved rules" in page.text and "study-trend-chart-title" in page.text
    listed = client.get(reverse("trending:chart_list") + "?q=SYN-SL")
    assert chart.identifier in listed.text and "SYN-SL · Long-term" in listed.text


def test_rules_are_drafted_and_approved_through_their_pages(client, studied):
    people = studied["people"]
    chart = chart_of(people, studied["studies"][0])
    login(client, people["quality"])
    url = reverse("trending:limits_new", args=[chart.pk])
    form = client.get(url)
    assert "Confidence of the prediction intervals" in form.text and "Baseline" not in form.text
    refused = client.post(url, {"rules": ["change"], "confidence": "99", "reason": "Rules"})
    assert refused.status_code == 422 and not Limits.objects.exists()
    done = client.post(
        url,
        {
            "rules": ["prediction", "change", "projection"],
            "confidence": "99",
            "min_times": "4",
            "min_studies": "3",
            "change_amount": "5",
            "change_percent": "on",
            "shelf_life_months": "24",
            "rationale": "Synthetic stability trend procedure",
            "reason": "First rules",
        },
    )
    limits = Limits.objects.get()
    assert done.status_code == 302 and limits.basis == "stability"
    assert (limits.change_amount, limits.change_percent) == (Decimal("5"), True)
    page = client.get(reverse("trending:limits_detail", args=[limits.pk]))
    assert "Rules v1" in page.text and "5 % of the initial result" in page.text
    assert "another quality person approves it" in page.text
    login(client, people["quality2"])
    page = client.get(reverse("trending:limits_detail", args=[limits.pk]))
    assert "Approve rules" in page.text
    sign = reverse("trending:limits_approve", args=[limits.pk])
    assert "these rules and settings" in client.get(sign).text
    signed = client.post(
        sign,
        {
            "signature_username": people["quality2"].username,
            "pin": PIN,
            "expected_revision": limits.revision,
            "reason": "Independent review",
        },
    )
    assert signed.status_code == 302
    limits.refresh_from_db()
    assert limits.state == Limits.State.APPROVED


def test_alerts_show_on_the_chart_the_study_the_pull_and_the_reminders(client, alerted):
    people, chart, study = alerted["people"], alerted["chart"], alerted["study"]
    login(client, people["reviewer"])
    page = client.get(reverse("trending:chart_detail", args=[chart.pk]))
    assert page.status_code == 200
    assert 'data-state="alert"' in page.text and "Alert, not evaluated" in page.text
    assert study.identifier in page.text and "274 days" in page.text
    assert "projects" in page.text and "prediction interval 97.39 to 99.148 %" in page.text
    page = client.get(reverse("stability:study_detail", args=[study.pk]))
    assert "Out-of-trend alerts" in page.text and "1 open alert" in page.text
    pull = alerted["tests"][3].pull
    page = client.get(reverse("stability:pull_detail", args=[pull.pk]))
    assert "Out-of-trend alerts" in page.text and chart.identifier in page.text
    other = alerted["tests"][2].pull
    assert (
        "Out-of-trend alerts"
        not in client.get(reverse("stability:pull_detail", args=[other.pk])).text
    )
    page = client.get(reverse("planning:reminders") + "?within=7")
    assert chart.identifier in page.text and study.identifier in page.text


def test_stability_alerts_are_evaluated_through_the_forms(client, alerted):
    people, chart, tests = alerted["people"], alerted["chart"], alerted["tests"]
    login(client, people["quality"])
    url = reverse("trending:evaluation_new", args=[chart.pk])
    form = client.get(url)
    assert f"{alerted['study'].identifier} at 274 days" in form.text
    done = client.post(url, {"alerts": [tests[3].pk], "reason": "Assay fell at 9 months"})
    evaluation = Evaluation.objects.get()
    assert done.status_code == 302
    page = client.get(reverse("trending:evaluation_detail", args=[evaluation.pk]))
    assert "Time point" in page.text and alerted["study"].identifier in page.text
    assert "Outside the 95 % prediction interval" in page.text
    assert not series_of(chart).open_alerts
    chart_page = client.get(reverse("trending:chart_detail", args=[chart.pk]))
    assert 'data-state="evaluated"' in chart_page.text and evaluation.identifier in chart_page.text


def test_a_draft_of_rules_is_changed_through_its_page(client, studied):
    people = studied["people"]
    chart = chart_of(people, studied["studies"][0])
    limits = drafted(people, chart)
    login(client, people["quality2"])
    url = reverse("trending:limits_edit", args=[limits.pk])
    form = client.get(url)
    assert form.status_code == 200 and 'value="12"' in form.text
    done = client.post(
        url,
        {
            "expected_revision": limits.revision,
            "rules": ["time_point"],
            "confidence": "95",
            "min_times": "4",
            "min_studies": "4",
            "rationale": "Only other studies",
            "reason": "Fewer rules",
        },
    )
    assert done.status_code == 302
    limits.refresh_from_db()
    assert limits.rules == ["time_point"] and limits.shelf_life_months is None
    stale = client.post(
        url,
        {
            "expected_revision": 1,
            "rules": ["change"],
            "confidence": "95",
            "min_times": "4",
            "min_studies": "4",
            "change_amount": "3",
            "rationale": "Stale",
            "reason": "Stale",
        },
    )
    assert stale.status_code == 422 and "Reload" in stale.text
