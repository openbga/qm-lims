"""The "Awaiting my approval" choice of the trend chart list and the queue behind it: the charts
with a draft version the signed-in quality person may approve by the approval service's own
independence rule, so that the quality dashboard's count and the list rows agree. Also the
"Open alerts" choice, which shows exactly the rows of ``charts_with_open_alerts``. Synthetic
data."""

from decimal import Decimal

import pytest
from django.urls import reverse

from trending import services
from trending.models import Chart
from trending.views import charts_to_approve, charts_with_open_alerts

from .conftest import reviewed_lot
from .test_services import approved, chart_of, charted  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
D = Decimal


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def entered(data, chart, who="author", **extra):
    return services.draft_limits(
        actor=data["people"][who],
        chart=chart,
        reason="Alert limits from the procedure",
        basis="entered",
        center=D("100"),
        lower=D("98.5"),
        upper=D("101.5"),
        rules=["beyond", "run"],
        run_length=9,
        trend_length=6,
        rationale="SOP-SYN-017 alert limits",
        **extra,
    )


def another_chart(data, first, stage):
    """A release chart of the same test at another stage (the specification states one)."""
    return Chart.objects.create(
        kind=Chart.Kind.RELEASE,
        material=first.material,
        stage=stage,
        test_code=first.test_code,
        name=first.name,
        unit=first.unit,
        decimals=first.decimals,
        created_by=data["people"]["author"],
    )


@pytest.fixture
def drafted(trend):
    """A draft by a person holding the analyst and quality roles that a third quality person
    changed, a draft by the author, and an approved version with no draft."""
    charts = {"edited": chart_of(trend)}
    charts["plain"] = another_chart(trend, charts["edited"], "finished")
    charts["approved"] = another_chart(trend, charts["edited"], "in_process")
    drafts = {"edited": entered(trend, charts["edited"], "analyst_quality")}
    limits = drafts["edited"]
    drafts["edited"] = services.change_limits(
        actor=trend["people"]["quality3"],
        limits=limits,
        expected_revision=limits.revision,
        reason="Synthetic: a wider run",
        basis="entered",
        center=D("100"),
        lower=D("98.5"),
        upper=D("101.5"),
        rules=["beyond", "run"],
        run_length=8,
        trend_length=6,
        rationale="SOP-SYN-017 alert limits",
    )
    drafts["plain"] = entered(trend, charts["plain"])
    approved(trend, entered(trend, charts["approved"]))
    return trend, charts, drafts


def test_the_chart_queue_holds_only_what_the_person_may_approve(drafted):
    data, charts, drafts = drafted
    people = data["people"]
    queue = charts_to_approve(people["approver"])
    assert set(queue) == {charts["edited"], charts["plain"]}
    since = {chart.pk: chart.waiting_since for chart in queue}
    assert since == {charts[name].pk: drafts[name].drafted_at for name in drafts}
    # The drafter holding several roles, and whoever changed the draft, never see it.
    assert set(charts_to_approve(people["analyst_quality"])) == {charts["plain"]}
    assert set(charts_to_approve(people["quality3"])) == {charts["plain"]}
    assert set(charts_to_approve(people["author"])) == {charts["edited"]}
    for name in ("approver", "author", "quality3", "analyst_quality"):
        allowed = set(charts_to_approve(people[name]))
        for key, limits in drafts.items():
            may = people[name].pk not in services.drafters(limits)
            assert (charts[key] in allowed) == may, (name, key)
    narrowed = Chart.objects.exclude(pk=charts["plain"].pk)
    assert set(charts_to_approve(people["approver"], narrowed)) == {charts["edited"]}
    # Approved, it leaves the queue.
    approved(data, drafts["plain"])
    assert set(charts_to_approve(people["approver"])) == {charts["edited"]}


def test_no_chart_is_queued_without_the_quality_role_or_an_active_account(drafted):
    data, _, _ = drafted
    people = data["people"]
    for name in ("analyst", "reviewer", "auditor", "admin"):
        assert not charts_to_approve(people[name]).exists(), name
    approver = people["approver"]
    approver.is_active = False
    approver.save(update_fields=["is_active"])
    assert not charts_to_approve(approver).exists()


def test_the_chart_list_shows_the_approval_queue(client, drafted, plain_static):
    data, charts, _ = drafted
    people = data["people"]
    url = reverse("trending:chart_list")
    client.force_login(people["author"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    assert page.paginator.count == charts_to_approve(people["author"]).count() == 1
    assert list(page.object_list) == [charts["edited"]]
    choices = [label for _, label in response.context["filter_form"].fields["status"].choices]
    assert choices[choices.index("Version drafted") + 1] == "Awaiting my approval"
    # It combines with the list's other filters.
    other = client.get(url, {"status": "mine", "stage": "finished"}).context["page_obj"]
    assert other.paginator.count == 0
    client.force_login(people["approver"])
    page = client.get(url, {"status": "mine"}).context["page_obj"]
    assert page.paginator.count == 2
    client.force_login(people["analyst"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200 and response.context["page_obj"].paginator.count == 0


def test_the_open_alerts_list_shows_the_charts_with_open_alerts(
    client,
    charted,  # noqa: F811
    plain_static,
):
    assert not charts_with_open_alerts().exists()
    reviewed_lot(charted, "103.0")
    assert list(charts_with_open_alerts()) == [charted["chart"]]
    client.force_login(charted["people"]["approver"])
    page = client.get(reverse("trending:chart_list"), {"status": "alerts"}).context["page_obj"]
    assert page.paginator.count == charts_with_open_alerts().count() == 1
    assert list(page.object_list) == list(charts_with_open_alerts())
