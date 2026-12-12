"""The sample holding time of a method version: stated when the draft is created, frozen with the
approved content only when stated, refused when it cannot be applied, offered again on the next
version, and read by testing from the approved content only."""

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from analytical.tests.conftest import login
from catalog import services
from catalog.forms import MethodRevisionForm
from catalog.models import MethodRevision
from config.integrations import MethodHoldingTimes
from core.models import AuditEvent

from .factories import approve, method_revision, window

pytestmark = pytest.mark.django_db(transaction=True)


def held_version(actor, method, hours=24, condition="2-8 °C"):
    start, end = window()
    return services.new_method_revision(
        actor=actor,
        method=method,
        technique="Membrane filtration",
        document_ref="SOP-SYN-MICRO rev 2",
        suitability_kind="validation",
        suitability_ref="VAL-SYN-MICRO",
        effective_from=start + timedelta(days=1),
        effective_until=end,
        reason="Holding time from the validated hold study",
        holding_hours=hours,
        holding_condition=condition,
    )


def test_a_holding_time_is_stated_with_the_draft_and_frozen_when_approved(people):
    first = method_revision(people["author"], code="micro")
    assert "holding_time" not in first.content() and first.holding_time is None
    draft = held_version(people["author"], first.method)
    assert draft.holding_time.sentence == "Start testing within 1 day of sampling; held at 2-8 °C"
    event = AuditEvent.objects.get(action="method_revision.created", object_id=str(draft.pk))
    assert event.after["holding_hours"] == 24 and event.after["holding_condition"] == "2-8 °C"
    approved = approve(draft, people["approver"])
    assert approved.approved_content["holding_time"] == {"hours": 24, "condition": "2-8 °C"}
    # The draft's content is fixed at creation, and an approved version never changes.
    with pytest.raises(DatabaseError), transaction.atomic():
        MethodRevision.objects.filter(pk=approved.pk).update(holding_hours=48)
    other = held_version(people["author"], first.method, hours=48)
    with pytest.raises(DatabaseError), transaction.atomic():
        MethodRevision.objects.filter(pk=other.pk).update(holding_hours=72)


def test_testing_reads_the_holding_time_of_approved_versions_only(people):
    first = method_revision(people["author"], code="micro")
    approve(first, people["approver"])
    draft = held_version(people["author"], first.method)
    source = MethodHoldingTimes()
    assert source.holding_times({("micro", 1), ("micro", 2), ("other", 1), ("micro", None)}) == {}
    approve(draft, people["approver"])
    assert source.holding_times({("micro", 1), ("micro", 2)}) == {
        ("micro", 2): {"hours": 24, "condition": "2-8 °C"}
    }


@pytest.mark.parametrize(
    "hours, condition, message",
    [
        (None, "2-8 °C", "condition applies"),
        (0, "", "from 1 hour"),
        (8761, "", "from 1 hour"),
        (24, " cold", "leading or trailing"),
    ],
)
def test_a_holding_time_that_cannot_be_applied_is_refused(people, hours, condition, message):
    first = method_revision(people["author"], code="micro")
    with pytest.raises(ValidationError, match=message):
        held_version(people["author"], first.method, hours=hours, condition=condition)
    assert MethodRevision.objects.filter(method=first.method).count() == 1


def test_the_database_refuses_a_condition_without_a_holding_time(people):
    row = method_revision(people["author"], code="micro")
    row.pk, row.version, row.holding_condition = None, 9, "2-8 °C"
    with pytest.raises(IntegrityError), transaction.atomic():
        row.save()


def test_the_form_takes_hours_or_days():
    start = timezone.now()
    base = {
        "technique": "Membrane filtration",
        "document_ref": "SOP-SYN-MICRO rev 2",
        "suitability_kind": "validation",
        "suitability_ref": "VAL-SYN-MICRO",
        "effective_from": start.strftime("%Y-%m-%dT%H:%M"),
        "effective_until": (start + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M"),
        "reason": "Synthetic",
    }
    form = MethodRevisionForm(
        {**base, "holding_amount": "2", "holding_unit": "days", "holding_condition": "2-8 °C"}
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["holding_hours"] == 48
    assert "holding_amount" not in form.cleaned_data and "holding_unit" not in form.cleaned_data
    form = MethodRevisionForm({**base, "holding_unit": "hours"})
    assert form.is_valid() and form.cleaned_data["holding_hours"] is None
    form = MethodRevisionForm(
        {**base, "holding_amount": "366", "holding_unit": "days", "holding_condition": ""}
    )
    assert not form.is_valid() and "365 days" in str(form.errors["holding_amount"])
    form = MethodRevisionForm({**base, "holding_unit": "hours", "holding_condition": "Cold"})
    assert not form.is_valid() and "condition applies" in str(form.errors["holding_amount"])


def test_the_pages_show_the_holding_time_and_start_the_next_version_with_it(client, people):
    first = method_revision(people["author"], code="micro")
    held_version(people["author"], first.method, hours=48)
    login(client, people["author"])
    page = client.get(reverse("catalog:method", args=[first.method.pk])).content.decode()
    assert "Sample holding time" in page
    assert "Start testing within 2 days of sampling; held at 2-8 °C" in page
    assert "Not stated" in page  # version 1
    form = client.get(reverse("catalog:method_version_new", args=[first.method.pk]))
    initial = form.context["form"].initial
    assert initial["holding_amount"] == 2 and initial["holding_unit"] == "days"
    assert initial["holding_condition"] == "2-8 °C"
