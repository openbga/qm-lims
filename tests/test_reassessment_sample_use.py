"""The quantity of the reassessment's sample each of its tests used: counted against what is left
of the sample taken, withdrawn when recorded in error, refused once the reassessment ends, kept
by the database and shown on the reassessment's page (synthetic data only)."""

from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from analytical import sample_use
from analytical.models import SampleUse, SampleUseWithdrawal
from core.models import AuditEvent
from quality import reassessment
from quality.models import Reassessment
from tests.test_reassessment import assign, begin, fresh, released_world, today
from tests.test_reassessment import world as world  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db(transaction=True)


def use(world, test, who="analyst", **changes):
    fields = {
        "actor": world["people"][who],
        "test": test,
        "source": sample_use.MATERIAL,
        "quantity": Decimal("2"),
        "quantity_unit": "g",
        "used_at": timezone.now(),
        "note": "Weighed for the reassessment (synthetic)",
    }
    fields.update(changes)
    return sample_use.record_use(**fields)


def test_a_reassessment_test_records_what_it_used_of_the_sample_taken(world):
    item = begin(world, who="author")  # 25 g, sampled today (the lot was released today)
    tests = assign(world, item)
    first, second = tests["identity"], tests["impurity"]
    revision = fresh(item).revision
    assert world["people"]["analyst"].pk not in reassessment.author_ids(fresh(item))
    recorded = use(world, first)
    assert recorded.taken_from == "SYN-RA-S001" and recorded.sample is None
    use(world, second, quantity=Decimal("500"), quantity_unit="mg")
    assert sample_use.held(reassessment=fresh(item)).left == Decimal("22.5")
    assert fresh(item).revision == revision + 2
    # Whoever recorded a use produced test data: another quality person concludes it.
    assert world["people"]["analyst"].pk in reassessment.author_ids(fresh(item))
    refused = [
        ({"quantity": Decimal("23")}, "Only 22.5 g is left of SYN-RA-S001"),
        ({"quantity_unit": "mL"}, "is counted in g"),
        (
            {
                "used_at": timezone.make_aware(datetime.combine(today(), time.min))
                - timedelta(minutes=1)
            },
            "before the day it was sampled",
        ),
        ({"source": "sample"}, "Choose the reassessment sample"),
    ]
    for changes, message in refused:
        with pytest.raises(ValidationError, match=message):
            use(world, first, **changes)
    sample_use.withdraw_use(actor=world["people"]["analyst"], use=recorded, reason="Wrong test")
    assert sample_use.held(reassessment=fresh(item)).left == Decimal("24.5")
    event = AuditEvent.objects.get(action="sample_use.withdrawn", object_id=str(first.pk))
    assert (event.after["left"], event.after["left_unit"]) == ("24.5", "g")


def test_nothing_is_recorded_once_the_reassessment_is_withdrawn(world):
    item = begin(world, who="author")
    test = assign(world, item)["identity"]
    recorded = use(world, test)
    with transaction.atomic():
        # The reassessment ends; its record is guarded, so only its state changes here.
        Reassessment.objects.filter(pk=item.pk).update(
            state="withdrawn", decided_at=timezone.now(), decision_reason="Started in error"
        )
    with pytest.raises(ValidationError, match="was withdrawn"):
        use(world, test)
    with pytest.raises(ValidationError, match="was withdrawn"):
        sample_use.withdraw_use(actor=world["people"]["analyst"], use=recorded, reason="Late")
    row = {
        "test": test,
        "quantity": Decimal("1"),
        "quantity_unit": "g",
        "used_at": timezone.now(),
        "recorded_by": world["people"]["analyst"],
    }
    with pytest.raises(DatabaseError, match="while the reassessment is open"), transaction.atomic():
        SampleUse.objects.create(**row)
    with pytest.raises(DatabaseError, match="while its test is open"), transaction.atomic():
        SampleUseWithdrawal.objects.create(
            use=recorded, reason="Typed", withdrawn_by=world["people"]["analyst"]
        )


def test_the_reassessment_page_shows_what_its_tests_used(client, django_user_model):
    world = released_world(django_user_model)
    item = begin(world, who="author")
    test = assign(world, item)["identity"]
    use(world, test, quantity=Decimal("1.5"))
    client.force_login(world["people"]["author"])
    page = client.get(reverse("quality:reassessment_detail", args=[item.pk])).content.decode()
    assert "Left after tests" in page and "23.5 g" in page
    assert "Used by tests" in page and f"T-{test.pk}" in page
