"""A lot sample's label carries what its sampling record in force says (21 CFR 211.84(c)(5)):
the material, the lot, the containers sampled, when and by whom; a correction replaces it."""

from datetime import timedelta

import pytest
from django.utils import timezone

from catalog.tests.conftest import people  # noqa: F401  (overrides the laboratory users here)
from core.people import person
from labels import kinds
from sampling import services
from sampling.tests.test_services import assign, ready, sample  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_sample_label_carries_its_sampling_record_in_force(people, ready):  # noqa: F811
    assign(people, ready)
    record = sample(people, ready, reference="SYN-S-LB-9")
    label = kinds.sample_label(record.sample)
    assert (label.title, label.identifier) == ("Sample", "SYN-S-LB-9")
    assert dict(label.lines) == {
        "Material": ready["lot"].material,
        "Lot": "SYN-LOT-A1",
        "Containers": "C1, C2, C5, C9",
        "Sampled": timezone.localtime(record.sampled_at).strftime("%Y-%m-%d %H:%M"),
        "By": person(people["analyst"]),
    }

    corrected = services.correct_sampling(
        actor=people["analyst"],
        record=record,
        sampled_at=record.sampled_at - timedelta(minutes=30),
        containers_total=9,
        containers_sampled=4,
        container_ids="C3, C4, C6, C8",
        quantity=record.quantity,
        quantity_unit=record.quantity_unit,
        location=record.location,
        reason="Synthetic correction of the containers sampled",
    )
    found = dict(kinds.sample_label(record.sample).lines)
    assert found["Containers"] == "C3, C4, C6, C8"
    assert found["Sampled"] == timezone.localtime(corrected.sampled_at).strftime("%Y-%m-%d %H:%M")
