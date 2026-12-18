"""The Scan page: the identifier a scanner types opens its record."""

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.urls import reverse

from core.models import AuditEvent
from labels import kinds
from labels.forms import MAX_CODE
from laboratory.tests.helpers import make_equipment, make_lot, make_reagent, make_sample
from stability import services as stability

pytestmark = pytest.mark.django_db(transaction=True)

SCAN = "labels:scan"


def scan(client, code):
    return client.get(reverse(SCAN), {"code": code})


def test_every_kind_names_an_identifier_field_and_a_record_page():
    assert [kind.key for kind in kinds.KINDS] == list(kinds.BY_KEY)
    for kind in kinds.KINDS:
        model = apps.get_model(kind.model)
        assert model._meta.get_field(kind.field).unique, kind.key
        assert reverse(kind.url, args=[1])
    assert set(kinds.LABELS) == {
        "sample",
        "aliquot",
        "cleaning_sample",
        "reserve",
        "location",
        "reagent",
        "equipment",
    }


def test_one_record_opens_at_once(people, client):
    lot = make_lot(people, "SYN-LOT-SC-1")
    sample = make_sample(people, lot=lot, reference="SYN-S-SC-1")
    reagent = make_reagent(people, "RG-SC-1")
    item = make_equipment(people, "BAL-SC-1", ready=False)
    at = stability.record_location(
        actor=people["analyst"],
        reason="Synthetic register",
        code="CAB-SC-1",
        name="Synthetic cabinet",
        condition="15–25 °C",
    )
    client.force_login(people["reviewer"])
    events = AuditEvent.objects.count()
    for code, url in (
        ("SYN-LOT-SC-1", reverse("quality:lot_detail", args=[lot.pk])),
        ("SYN-S-SC-1", reverse("sampling:sample_detail", args=[sample.pk])),
        ("RG-SC-1", reverse("laboratory:reagent_detail", args=[reagent.pk])),
        ("BAL-SC-1", reverse("laboratory:equipment_detail", args=[item.pk])),
        ("CAB-SC-1", reverse("stability:location_detail", args=[at.pk])),
        ("  RG-SC-1\t", reverse("laboratory:reagent_detail", args=[reagent.pk])),
    ):
        response = scan(client, code)
        assert (response.status_code, response["Location"]) == (302, url), code
    assert AuditEvent.objects.count() == events  # scanning records nothing


def test_an_exact_match_wins_over_one_that_differs_in_case(people, client):
    reagent = make_reagent(people, "RG-SC-2")
    item = make_equipment(people, "rg-sc-2", ready=False)
    client.force_login(people["analyst"])
    assert scan(client, "rg-sc-2")["Location"] == reverse(
        "laboratory:equipment_detail", args=[item.pk]
    )
    assert scan(client, "RG-SC-2")["Location"] == reverse(
        "laboratory:reagent_detail", args=[reagent.pk]
    )
    # Typed by hand in another case, the identifier still finds both.
    response = scan(client, "Rg-Sc-2")
    assert response.status_code == 200
    assert [m.identifier for m in response.context["matches"]] == ["RG-SC-2", "rg-sc-2"]


def test_records_of_different_kinds_that_share_an_identifier_are_listed(people, client):
    lot = make_lot(people, "SYN-SHARED-1")
    reagent = make_reagent(people, "SYN-SHARED-1")
    client.force_login(people["auditor"])
    response = scan(client, "SYN-SHARED-1")
    assert response.status_code == 200
    html = response.content.decode()
    assert "Records with this identifier" in html
    assert reverse("quality:lot_detail", args=[lot.pk]) in html
    assert reverse("laboratory:reagent_detail", args=[reagent.pk]) in html
    assert [m.kind.key for m in response.context["matches"]] == ["lot", "reagent"]
    assert response.context["form"]["code"].value() in (None, "")


def test_an_identifier_nothing_has_says_so_and_leaves_the_field_empty(people, client):
    client.force_login(people["quality"])
    response = scan(client, "NO-SUCH-ID")
    assert response.status_code == 200
    html = response.content.decode()
    assert "Nothing has the identifier" in html and "NO-SUCH-ID" in html
    assert 'value="NO-SUCH-ID"' not in html
    assert "autofocus" in html


def test_an_empty_or_overlong_identifier_is_refused(people, client):
    client.force_login(people["analyst"])
    assert client.get(reverse(SCAN)).status_code == 200
    empty = scan(client, "   ")
    assert empty.status_code == 422
    assert "Scan a label, or type an identifier." in empty.content.decode()
    assert scan(client, "X" * (MAX_CODE + 1)).status_code == 422


def test_scanning_needs_a_signed_in_reader(people, client):
    assert client.get(reverse(SCAN)).status_code == 302
    nobody = get_user_model().objects.create_user("no-role-sc", password="synthetic-pw-2")
    client.force_login(nobody)
    assert scan(client, "anything").status_code == 403
    client.force_login(people["admin"])
    assert client.get(reverse(SCAN)).status_code == 200
    assert client.post(reverse(SCAN)).status_code == 405


def test_scan_is_in_the_sidebar(people, client):
    client.force_login(people["analyst"])
    html = client.get(reverse("quality:flow")).content.decode()
    assert f'href="{reverse(SCAN)}"' in html
