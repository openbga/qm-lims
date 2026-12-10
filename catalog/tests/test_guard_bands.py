"""A specification line's guard band other than U and its non-binary statement on PostgreSQL:
the multiplier r is entered on the add-test form with guarded acceptance or a non-binary
statement, checked by the services and the database, audited, frozen with r and the guard band
w (r U rounded up to the precision of the results) into the oq.test-requirement/7 payload, and
shown on the specification's pages; simple acceptance takes no multiplier, and a guarded line
with w = U keeps the content it always had."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from analytical.contracts import parse_requirement
from catalog import forms as catalog_forms
from catalog import services
from catalog.models import SpecificationTest
from core.models import AuditEvent

from .factories import PASSWORD, approve, numeric_line
from .test_decision_rules import draft, form_data, guarded_line  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db(transaction=True)

NON_BINARY = {
    "rule": "non_binary",
    "uncertainty": "0.8",
    "coverage_factor": "2",
    "basis": "Uncertainty budget UB-12 rev 3",
    "multiplier": "1",
    "guard_band": "0.8",
}


def test_the_form_takes_a_multiplier_with_a_rule_that_has_a_guard_band(draft):  # noqa: F811
    _, _, method = draft
    form = catalog_forms.TestLineForm(
        form_data(method, decision_rule="non_binary", guard_band_multiplier="1.5")
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["guard_band_multiplier"] == Decimal("1.5")
    for changes, field, message in [
        (
            {"decision_rule": "non_binary", "uncertainty": ""},
            "uncertainty",
            "A non-binary statement needs the expanded uncertainty U",
        ),
        (
            {
                "decision_rule": "simple",
                "uncertainty": "",
                "coverage_factor": "",
                "uncertainty_basis": "",
                "guard_band_multiplier": "1.5",
            },
            "guard_band_multiplier",
            "only with the expanded uncertainty",
        ),
        ({"guard_band_multiplier": "0.555"}, "guard_band_multiplier", "2 decimal places"),
    ]:
        form = catalog_forms.TestLineForm(form_data(method, **changes))
        assert not form.is_valid()
        assert message in " ".join(form.errors[field]), form.errors


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"decision_rule": "simple", "guard_band_multiplier": Decimal("1.5")}, "simple"),
        ({"guard_band_multiplier": Decimal("3.5")}, "at most 3"),
        ({"guard_band_multiplier": Decimal("0")}, "greater than 0"),
        ({"guard_band_multiplier": Decimal("3"), "uncertainty": Decimal("1.7")}, "leaves no"),
    ],
)
def test_the_services_refuse_a_multiplier_they_cannot_apply(people, draft, changes, message):  # noqa: F811
    _, revision, method = draft
    with pytest.raises(ValidationError) as caught:
        guarded_line(people, revision, method, **changes)
    errors = caught.value.message_dict
    field = "uncertainty" if message == "leaves no" else "guard_band_multiplier"
    assert message in " ".join(errors[field]), errors
    assert not revision.tests.exists()


def test_a_non_binary_line_is_added_audited_approved_and_frozen(people, draft):  # noqa: F811
    mat, revision, method = draft
    line = guarded_line(people, revision, method, decision_rule="non_binary")
    assert line.content()["decision_rule"] == NON_BINARY
    event = AuditEvent.objects.filter(action="specification_revision.test_added").latest(
        "occurred_at"
    )
    assert event.after["decision_rule"] == NON_BINARY
    assert line.limit_text == (
        "95 – 105 %; non-binary statement, U = 0.8 % (k = 2), guard band w = U = 0.8 %: pass "
        "from 95.8 to 104.2 %; conditional pass up to the limits, conditional fail up to 0.8 % "
        "beyond them, fail further out"
    )
    approved = approve(revision, people["approver"])
    assert approved.approved_content["tests"][0]["decision_rule"] == NON_BINARY
    (frozen,) = services.resolve_requirements(material=mat, stage="finished")["tests"]
    payload = services.test_requirement(frozen, "catalog:spec-chem@v1")
    assert payload["schema"] == "oq.test-requirement/7"
    spec = parse_requirement(payload)
    assert spec.is_non_binary
    assert spec.acceptance_limits == (Decimal("95.0"), Decimal("105.0"))
    # The payload helper judges conformity against the limits as stated.
    assert services.conforms(frozen, "95.1") is True
    assert services.conforms(frozen, "94.9") is False


def test_a_guarded_line_with_a_multiplier_freezes_r_and_w_rounded_up(people, draft):  # noqa: F811
    _, revision, method = draft
    line = guarded_line(people, revision, method, guard_band_multiplier=Decimal("0.83"))
    assert line.content()["decision_rule"] == {
        "rule": "guarded",
        "uncertainty": "0.8",
        "coverage_factor": "2",
        "basis": "Uncertainty budget UB-12 rev 3",
        "multiplier": "0.83",
        "guard_band": "0.7",
    }
    assert line.limit_text == (
        "95 – 105 %; guarded acceptance, U = 0.8 % (k = 2), guard band w = 0.83 U = 0.7 %, "
        "rounded up to the precision of the results: accepted from 95.7 to 104.3 %"
    )
    # A multiplier of 1 is the guard band of U: the line keeps the content it always had.
    same = guarded_line(
        people, revision, method, code="assay-1", guard_band_multiplier=Decimal("1.00")
    )
    assert set(same.content()["decision_rule"]) == {
        "rule",
        "uncertainty",
        "coverage_factor",
        "basis",
    }


def test_the_database_refuses_a_multiplier_out_of_place(people, draft):  # noqa: F811
    _, revision, method = draft
    simple = numeric_line(people["author"], revision, method, code="assay")
    guarded = guarded_line(people, revision, method, code="assay-g")
    for line, changes in (
        (simple, {"guard_band_multiplier": Decimal("1.5")}),
        (guarded, {"guard_band_multiplier": Decimal("0")}),
        (guarded, {"guard_band_multiplier": Decimal("3.5")}),
        (guarded, {"decision_rule": "simple", "guard_band_multiplier": Decimal("1.5")}),
        (simple, {"decision_rule": "non_binary"}),  # without U
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            SpecificationTest.objects.filter(pk=line.pk).update(**changes)


def test_the_add_test_page_adds_a_non_binary_line_and_the_version_page_shows_it(
    client,
    people,
    draft,  # noqa: F811
):
    _, revision, method = draft
    client.login(username=people["author"].username, password=PASSWORD)
    url = reverse("catalog:test_new", args=[revision.pk])
    page = client.get(url).content.decode()
    assert "Guard band multiplier r" in page and "Non-binary statement" in page
    response = client.post(
        url, form_data(method, decision_rule="non_binary", guard_band_multiplier="1.5")
    )
    assert response.status_code == 302, response.content.decode()[:2000]
    line = revision.tests.get()
    assert (line.decision_rule, line.guard_band_multiplier) == ("non_binary", Decimal("1.50"))
    text = client.get(reverse("catalog:specification_revision", args=[revision.pk])).content
    assert "non-binary statement, U = 0.8 % (k = 2), guard band w = 1.5 U = 1.2 %" in text.decode()
    refused = client.post(
        url, form_data(method, code="assay-2", decision_rule="simple", guard_band_multiplier="2")
    )
    assert refused.status_code == 422
    assert "simple acceptance has no guard band" in refused.content.decode()
