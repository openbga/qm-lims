"""Approval freezes a sample-unit plan without changing past line contracts."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction

from catalog import forms, services
from catalog.models import SpecificationTest
from catalog.tests.factories import approve
from catalog.tests.test_attribute_schemes import draft as draft
from catalog.tests.test_stage_tables import form_data

pytestmark = pytest.mark.django_db(transaction=True)


def data(method, **changes):
    return form_data(
        method,
        **(
            {
                "code": "units",
                "name": "Synthetic units",
                "result_type": "count",
                "unit": "CFU/g",
                "stage_table": "",
                "reporting_decimals": "",
                "lower_limit": "",
                "unit_n": "5",
                "unit_c": "2",
                "unit_m": "10",
                "unit_upper": "20",
                "unit_modes": "3",
            }
            | changes
        ),
    )


def test_approval_freezes_the_plan(people, draft):
    _, revision, method = draft
    stale = revision.revision
    form = forms.TestLineForm(data(method))
    assert form.is_valid(), form.errors
    line = services.add_test_line(actor=people["author"], revision=revision, **form.cleaned_data)
    assert line.upper_limit == Decimal("20")
    with pytest.raises(services.ApplicabilityHold, match="all sample units"):
        services.conforms(line.content(), "4")
    assert "m = 10" in line.limit_text and "M = 20" in line.limit_text
    with pytest.raises(ValidationError, match="Record changed"):
        approve(revision, people["approver"], expected_revision=stale)
    revision.refresh_from_db()
    assert revision.status == "draft"
    approved = approve(revision, people["approver"])
    assert approved.approved_content["tests"][0]["unit_plan"] == line.unit_plan
    with pytest.raises(DatabaseError), transaction.atomic():
        SpecificationTest.objects.filter(pk=line.pk).update(unit_plan=None)


def test_plan_cannot_be_combined_with_other_sampling_or_replication(people, draft):
    _, revision, method = draft
    for changes in (
        {"unit_upper": ""},
        {"unit_m": "20"},
        {"unit_c": "6"},
        {
            "result_type": "qualitative",
            "expected_result": "absent",
            "expected_text": "Absent",
            "unit": "",
            "unit_m": "",
            "unit_upper": "",
        },
        {"per_container": "on"},
        {"replicates": "2"},
        {"reporting_decimals": "1"},
    ):
        form = forms.TestLineForm(data(method, **changes))
        if form.is_valid():
            with pytest.raises(ValidationError):
                services.add_test_line(
                    actor=people["author"], revision=revision, **form.cleaned_data
                )
    assert not revision.tests.exists()
