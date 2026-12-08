"""The quantity of sample a test used on the test's page, its form and withdrawal pages and the
review page: offered to analysts on an open test of a lot, refused to other roles and once the
test was submitted, counted as the test's data, and recorded in any unit from a sample whose
receipt was not recorded (nothing is deducted from it)."""

from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from analytical import gates, sample_use, sample_use_views, services
from analytical.models import SampleUse, SampleUseWithdrawal

from .conftest import PIN, fresh, login, record, submit

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]


def _form(**changes):
    data = {
        "source": "sample",
        "quantity": "2",
        "quantity_unit": "units",
        "used_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
        "note": "Two tablets crushed for preparation 1 (synthetic)",
    }
    data.update(changes)
    return data


def test_an_analyst_records_and_withdraws_the_sample_a_test_used(client, people, assigned):
    _, sample, tests = assigned
    test = tests["identity"]
    detail = reverse("analytical:test_detail", args=[test.pk])
    new = reverse("analytical:sample_use_new", args=[test.pk])
    login(client, people["analyst"])
    page = client.get(detail).content.decode()
    assert "Sample used" in page and new in page and "No quantity recorded" in page
    form = client.get(new).content.decode()
    # No receipt was recorded for this sample: any unit, and nothing is deducted.
    assert "Sample SYN-LOT-1-S1 · quantity received not recorded" in form
    assert "Quantity received not recorded" in form
    assert '<option value="units"' in form and '<option value="mL"' in form
    response = client.post(new, _form())
    assert response.status_code == 302, response.context["form"].errors
    assert response.url == detail
    (used,) = SampleUse.objects.filter(test=test)
    assert used.amount == "2 units" and used.aliquot is None and used.sample == sample
    page = client.get(detail).content.decode()
    assert "2 units" in page and "Two tablets crushed" in page
    withdraw = reverse("analytical:sample_use_withdraw", args=[used.pk])
    assert withdraw in page
    # A refused quantity says why on the form.
    response = client.post(new, _form(quantity="0"))
    assert response.status_code == 422 or response.status_code == 200
    assert "more than zero" in response.content.decode()
    response = client.post(withdraw, {"reason": "Counted the wrong tablets"})
    assert response.status_code == 302
    assert SampleUseWithdrawal.objects.get(use=used).reason == "Counted the wrong tablets"
    page = client.get(detail).content.decode()
    assert "Withdrawn" in page and withdraw not in page
    assert gates.data_author_ids(test) >= {people["analyst"].pk}


def test_other_roles_see_what_was_used_but_record_nothing(client, people, assigned):
    _, _, tests = assigned
    test = tests["identity"]
    used = sample_use.record_use(
        actor=people["analyst"],
        test=test,
        source="sample",
        quantity=Decimal("1.25"),
        quantity_unit="g",
        used_at=timezone.now(),
    )
    new = reverse("analytical:sample_use_new", args=[test.pk])
    withdraw = reverse("analytical:sample_use_withdraw", args=[used.pk])
    other = tests["assay"]
    for who in ("reviewer", "quality", "auditor"):
        login(client, people[who])
        page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
        assert "1.25 g" in page and new not in page and withdraw not in page, who
        page = client.get(reverse("analytical:test_detail", args=[other.pk])).content.decode()
        assert "No quantity of sample was recorded for this test." in page, who
        assert client.get(new).status_code == 403, who
        assert client.post(new, _form()).status_code == 403, who
        assert client.post(withdraw, {"reason": "No"}).status_code == 403, who
    assert SampleUse.objects.count() == 1 and not SampleUseWithdrawal.objects.exists()


def test_a_submitted_test_keeps_what_it_used_for_review(client, people, assigned):
    _, _, tests = assigned
    test = tests["identity"]
    used = sample_use.record_use(
        actor=people["multi"],
        test=test,
        source="sample",
        quantity=Decimal("150"),
        quantity_unit="mg",
        used_at=timezone.now(),
    )
    record(people, test, "1.00")
    submit(people, test)
    login(client, people["analyst"])
    detail = reverse("analytical:test_detail", args=[test.pk])
    page = client.get(detail).content.decode()
    assert "150 mg" in page
    assert reverse("analytical:sample_use_new", args=[test.pk]) not in page
    assert reverse("analytical:sample_use_withdraw", args=[used.pk]) not in page
    response = client.get(reverse("analytical:sample_use_new", args=[test.pk]), follow=True)
    assert "is awaiting review: it records nothing more" in response.content.decode()
    with pytest.raises(Exception, match="records nothing more"):
        sample_use.record_use(
            actor=people["analyst"],
            test=fresh(test),
            source="sample",
            quantity=Decimal("1"),
            quantity_unit="g",
            used_at=timezone.now(),
        )
    with pytest.raises(Exception, match="kept as recorded"):
        sample_use.withdraw_use(actor=people["analyst"], use=used, reason="Late")
    # The reviewer sees it on the review page; whoever recorded it does not review the test.
    login(client, people["reviewer"])
    page = client.get(reverse("analytical:test_review", args=[test.pk])).content.decode()
    assert "Sample used" in page and "150 mg of SYN-LOT-1-S1" in page
    assert people["multi"].pk in gates.data_author_ids(fresh(test))
    with pytest.raises(Exception, match="your own test"):
        services.review_test(
            actor=people["multi"],
            pin=PIN,
            test=fresh(test),
            expected_revision=fresh(test).revision,
            reason="Self",
        )


def test_the_review_page_says_when_no_quantity_was_recorded(client, people, assigned):
    _, _, tests = assigned
    test = record(people, tests["identity"], "1.00")
    submit(people, test)
    login(client, people["reviewer"])
    page = client.get(reverse("analytical:test_review", args=[test.pk])).content.decode()
    assert "Sample used" in page and "Not recorded" in page


def test_a_use_marks_the_requirement_tested_here(people, assigned):
    lot, _, tests = assigned
    assert gates.tested_here(lot, "identity") == ""
    sample_use.record_use(
        actor=people["analyst"],
        test=tests["identity"],
        source="sample",
        quantity=Decimal("1"),
        quantity_unit="g",
        used_at=timezone.now(),
    )
    assert "a quantity of sample used" in gates.tested_here(lot, "identity")
    # Withdrawn as recorded in error, it is no laboratory work.
    (used,) = SampleUse.objects.filter(test=tests["identity"])
    sample_use.withdraw_use(actor=people["analyst"], use=used, reason="Wrong test")
    assert gates.tested_here(lot, "identity") == ""


def test_the_panel_belongs_to_the_tests_of_a_lot(people, assigned):
    _, _, tests = assigned
    test = tests["identity"]
    test.lot_id = None  # as a stability pull's or a reassessment's test
    assert sample_use_views.test_panel(test, people["analyst"]) is None
    assert "tests of a lot" in sample_use.record_refusal(test)
