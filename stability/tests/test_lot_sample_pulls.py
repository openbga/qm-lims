"""A lot sample that is a stability pull's material is not disposed of while the pull may still
be tested."""

import pytest
from django.core.exceptions import ValidationError

from sampling import receipts
from stability import services

from .helpers import make_sample, pulled, started_study

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_pulls_material_is_kept_until_the_pull_is_accepted(people):
    study = started_study(people)
    pull = pulled(people, study)
    sample = make_sample(people, study.lot, "STB-PULL-S1")
    services.attach_pull_evidence(
        actor=people["analyst2"], pull=pull, sample_reference=sample.reference, reason="Linked"
    )
    blockers = receipts.disposal_blockers(sample)
    expected = f"Stability pull {pull.label} takes its material from this sample and is not "
    assert expected + "accepted yet." in blockers
    with pytest.raises(ValidationError, match="Stability pull"):
        receipts.dispose_sample(
            actor=people["analyst"], sample=sample, method="Waste", reason="Not needed"
        )
