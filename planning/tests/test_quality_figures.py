"""Period, evidence, access and drill-down checks for Lots and investigations."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytical import services as analytical
from core.models import RuleSet
from core.services import sign_transition
from laboratory.tests.helpers import PIN
from planning import figures
from quality import rejection
from quality.models import Lot
from quality.services import receive_lot
from tests.overview_counts import listed
from tests.receipts import on_site_receipt

from .conftest import fresh, lot_tests
from .test_figures import record, review, submit, url

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]
PAGE = "quality_figures"
LISTS = ("decided_lots", "oos_results")


@pytest.fixture
def rules(people):
    return RuleSet.objects.create(
        code="syn-quality-figures",
        status="approved",
        segment="chemical",
        effective_from=datetime(2020, 1, 1, tzinfo=UTC),
        effective_until=datetime(2040, 1, 1, tzinfo=UTC),
        author=people["quality"],
        policy={
            "required_tests": ["identity"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
    )


def received(people, rules, number, at, receipt_on=None):
    with mock.patch("django.utils.timezone.now", return_value=at):
        if receipt_on is None:
            return Lot.objects.create(
                number=number,
                material="Synthetic powder",
                rules=rules,
                created_by=people["analyst"],
            )
        return receive_lot(
            actor=people["analyst"],
            number=number,
            material="Synthetic powder",
            rules=rules,
            reason="Synthetic receipt",
            receipt=on_site_receipt(received_on=receipt_on),
        )


def sign_lot(people, lot, at, state):
    """Use the signature contract to isolate the figures from release prerequisites."""

    def apply(locked):
        locked.state = state

    with mock.patch("django.utils.timezone.now", return_value=at):
        if state == "rejected":
            return rejection.reject_lot(
                actor=people["quality"],
                pin=PIN,
                lot=lot,
                expected_revision=lot.revision,
                grounds="receipt",
                reason="Synthetic signed rejection",
                basis=rejection.rejection_preview(lot).basis,
            )
        return sign_transition(
            actor=people["quality"],
            pin=PIN,
            obj=lot,
            expected_revision=lot.revision,
            meaning="approved" if state == "released" else state,
            reason="Synthetic signed decision",
            permission="quality",
            apply=apply,
        )


def values(response):
    return [period["measures"] for period in response.context["periods"]]


def check_count_links(client, response):
    for row in response.context["summary"]:
        for cell in row["cells"]:
            if cell["url"]:
                target = client.get(cell["url"])
                assert target.status_code == 200, cell["url"]
                assert listed(target) == cell["value"], (row["label"], cell)
                assert cell["url"].replace("&", "&amp;") in response.content.decode()


def test_lot_decisions_use_local_signature_days_across_dst(client, people, rules):
    day = date(2026, 3, 8)  # New York jumps from 01:59 to 03:00.
    with timezone.override(ZoneInfo("America/New_York")):
        start, until = figures.period_bounds(day, day)
        assert (start.utcoffset(), until.utcoffset()) == (timedelta(hours=-5), timedelta(hours=-4))
        start, until = start.astimezone(UTC), until.astimezone(UTC)
        instant = timedelta(microseconds=1)
        prior = received(people, rules, "SYN-PREVIOUS", start - timedelta(days=3))
        released = received(people, rules, "SYN-RELEASED", start - timedelta(minutes=4))
        rejected = received(
            people, rules, "SYN-REJECTED", start - timedelta(days=1), day - timedelta(days=4)
        )
        after = received(people, rules, "SYN-AFTER", start)
        cancelled = received(people, rules, "SYN-CANCELLED", start, receipt_on=day)
        sign_lot(people, prior, start - instant, "released")
        sign_lot(people, released, start, "released")
        sign_lot(people, rejected, until - instant, "rejected")
        sign_lot(people, after, until, "released")
        with mock.patch("django.utils.timezone.now", return_value=start):
            rejection.cancel_receipt(
                actor=people["quality"],
                pin=PIN,
                lot=cancelled,
                expected_revision=cancelled.revision,
                reason="Synthetic lot received in error",
                basis=rejection.cancellation_preview(cancelled).basis,
            )

        client.force_login(people["auditor"])
        response = client.get(url(PAGE, start=day, end=day))
        current, previous = values(response)
        assert (current["decided"], current["released"], current["rejected"]) == (2, 1, 1)
        assert current["released_share"] == Decimal("50")
        assert (current["median"], current["ninth"]) == (Decimal("2.5"), 4)
        assert (previous["decided"], previous["released_share"]) == (1, Decimal("100"))
        check_count_links(client, response)
        drilldown = client.get(url("decided_lots", start=day, end=day))
        assert [(lot.number, lot.qc_days) for lot in drilldown.context["page_obj"]] == [
            (released.number, 1),
            (rejected.number, 4),
        ]
        assert "Creation day used" in drilldown.content.decode()


def test_oos_uses_submission_day_and_outcome_at_reading(client, people):
    today = timezone.localdate()
    day = today - timedelta(days=1)
    zone = ZoneInfo("America/New_York")
    with timezone.override(zone):
        since, until = figures.period_bounds(day, day)
        tests = lot_tests(people, "SYN-OOS", codes=("identity", "water"))
        another = lot_tests(people, "SYN-OOS-2", codes=("identity",))
        later = lot_tests(people, "SYN-OOS-3", codes=("identity",))
        open_test = lot_tests(people, "SYN-OOS-4", codes=("identity",))["identity"]
        confirmed = tests["identity"]
        invalidated = another["identity"]
        for test in (confirmed, invalidated, later["identity"], open_test):
            record(people, test, "1.30")
        record(people, tests["water"], "0.20")
        with mock.patch("django.utils.timezone.now", return_value=since):
            _, confirmed_case = submit(people, confirmed)
            submit(people, tests["water"])
            submit(people, open_test)
        with mock.patch(
            "django.utils.timezone.now",
            return_value=until.astimezone(UTC) - timedelta(microseconds=1),
        ):
            _, invalidated_case = submit(people, invalidated)
        with mock.patch("django.utils.timezone.now", return_value=until):
            submit(people, later["identity"])

        client.force_login(people["reviewer"])
        address = url(PAGE, start=day, end=day)
        response = client.get(address)
        check_count_links(client, response)
        current, previous = values(response)
        assert (current["oos"], current["open"], current["invalidated_share"]) == (3, 3, None)
        assert previous["oos"] == 0

        for test, case in ((confirmed, confirmed_case), (invalidated, invalidated_case)):
            review(people, test)
            analytical.add_entry(
                actor=people["analyst"],
                investigation=case,
                kind="assessment",
                text="Synthetic investigation checked the source data.",
            )
        case = fresh(invalidated_case)
        analytical.authorize_retest(
            actor=people["quality"],
            pin=PIN,
            investigation=case,
            expected_revision=case.revision,
            kind="retest",
            reason="Synthetic assignable cause found",
        )
        retest = case.tests.get()
        record(people, retest, "1.00")
        submit(people, retest)
        review(people, retest)
        for case, outcome, cause in (
            (confirmed_case, "confirmed", ""),
            (invalidated_case, "invalidated", "Synthetic documented setup error"),
        ):
            case = fresh(case)
            analytical.conclude(
                actor=people["quality"],
                pin=PIN,
                investigation=case,
                expected_revision=case.revision,
                outcome=outcome,
                assignable_cause=cause,
                reason="Synthetic conclusion",
                no_nonconformance_reason="Synthetic exercise",
            )
        response = client.get(address)
        current, _ = values(response)
        assert (current["oos"], current["open"], current["confirmed"], current["invalidated"]) == (
            3,
            1,
            1,
            1,
        )
        assert current["invalidated_share"] == Decimal("50")
        assert b"The figures can change as cases conclude." in response.content
        check_count_links(client, response)


def test_period_validation_empty_values_and_all_links(client, people):
    client.force_login(people["admin"])
    today = timezone.localdate()
    for name in (PAGE, *LISTS):
        valid = client.get(url(name, start=today - timedelta(days=365), end=today))
        assert valid.status_code == 200 and not valid.context["invalid"]
        for start, end in (
            (today - timedelta(days=366), today),
            (today, "bad"),
            ("9998-12-31", today),
        ):
            invalid = client.get(url(name, start=start, end=end))
            assert invalid.status_code == 200 and invalid.context["invalid"]
            if name != PAGE:
                assert listed(invalid) == 0
    first_day = date(1900, 1, 1)
    response = client.get(url(PAGE, start=first_day, end=date(1901, 1, 1)))
    assert not response.context["invalid"]
    check_count_links(client, response)
    for period in values(response):
        assert all(period[key] == 0 for key in ("decided", "oos", "released", "open"))
        assert all(
            period[key] is None
            for key in ("median", "ninth", "released_share", "invalidated_share")
        )


def test_figures_and_drilldowns_require_a_reader_role(client, people, django_user_model):
    for name in (PAGE, *LISTS):
        assert client.get(url(name)).status_code == 302
    for role in ("analyst", "admin", "auditor", "reviewer", "quality"):
        client.force_login(people[role])
        status = 403 if role == "analyst" else 200
        for name in (PAGE, *LISTS):
            assert client.get(url(name)).status_code == status
        page = client.get(reverse("planning:work_list"))
        assert (url(PAGE) in [tab["url"] for tab in page.context["tabs"]]) == (status == 200)
        changelog = client.get(reverse("whatsnew:index")).content.decode()
        assert (f'href="{url(PAGE)}"' in changelog) == (status == 200)

    no_role = django_user_model.objects.create_user("synthetic_no_role", is_superuser=True)
    client.force_login(no_role)
    for name in (PAGE, *LISTS):
        assert client.get(url(name)).status_code == 403


def test_query_count_is_fixed_and_figures_do_not_name_people(client, people, rules):
    at = timezone.now()
    day = timezone.localdate(at)
    client.force_login(people["reviewer"])

    def fetch(start):
        with CaptureQueriesContext(connection) as queries:
            response = client.get(url(PAGE, start=start, end=day))
        for person in people.values():
            assert person.get_full_name() not in response.content.decode().split("<main", 1)[1]
        assert response.status_code == 200
        return len(queries), values(response)[0]["decided"]

    # First warm the shell; measure both URL spans before and after adding records.
    fetch(day)
    before, count = fetch(day)
    assert count == 0 and fetch(day - timedelta(days=365)) == (before, 0)

    for index in range(30):
        lot = received(people, rules, f"SYN-DECIDED-{index}", at)
        sign_lot(people, lot, at, "released")
    assert fetch(day) == fetch(day - timedelta(days=365)) == (before, 30)
    response = client.get(url("decided_lots", start=day, end=day))
    assert (len(response.context["page_obj"]), listed(response)) == (25, 30)
