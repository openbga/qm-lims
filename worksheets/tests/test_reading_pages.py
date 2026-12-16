"""The optional worksheet route is a manual entry in the existing Testing form."""

from decimal import Decimal

import pytest
from django.urls import reverse

from analytical import services as testing
from analytical.models import Observation
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_requirement_replacement import world as world  # noqa: F401
from worksheets.models import Checklist, ReadingOrigin
from worksheets.tests.test_link_pages import hidden, native
from worksheets.tests.test_links import assign, method_for, open_sheet, record, signed
from worksheets.tests.test_readings import approved, reviewed
from worksheets.tests.test_records import signed as signing_fields
from worksheets.tests.test_records import url

pytestmark = pytest.mark.django_db(transaction=True)


def entry(test):
    return reverse("analytical:observation_new", args=[test.pk])


def linked(sheet):
    return f"{entry(sheet.test)}?worksheet={sheet.pk}"


def test_approval_displays_the_optional_reading_and_review_never_supplies_a_number(
    client, integrated
):
    test = assign(integrated)
    analyst, quality, reviewer = (
        integrated["people"][n] for n in ("analyst", "approver", "reviewer")
    )
    client.force_login(analyst)
    new = url("checklist_new")
    data = {
        "method": integrated["method"].pk,
        "steps": "Check drawing reference",
        "reason": "Synthetic production records",
    }
    assert not client.get(new).context["form"]["allow_reading"].value()
    for invalid in ("not-specified", ["on", "on"]):
        assert client.post(new, data | {"allow_reading": invalid}).status_code == 422
    assert not Checklist.objects.exists()
    created = client.post(new, data | {"allow_reading": "on"})
    item = Checklist.objects.get()
    assert item.allow_reading and created.url == url("checklist", item)
    client.force_login(quality)
    approve = url("approve", item)
    for address in (created.url, approve):
        assert "One manual number" in client.get(address).content.decode()
    assert (
        "You approve the ordered steps and the manual reading option."
        in client.get(approve).content.decode()
    )
    assert client.post(approve, signing_fields(quality, item)).url == created.url
    item.refresh_from_db()
    sheet = open_sheet(integrated, test, item)
    record(sheet, note="Reference 100.70 only")
    submitted = signed(sheet, "submit")
    detail = url("detail", sheet)
    client.force_login(analyst)
    assert linked(sheet) not in client.get(detail).content.decode()
    assert client.get(linked(sheet)).url == native(test)
    sheet = signed(submitted, "review", reviewer)
    client.force_login(reviewer)
    assert linked(sheet) not in client.get(detail).content.decode()
    assert client.get(linked(sheet)).status_code == 403
    client.force_login(integrated["people"]["receiver"])
    assert linked(sheet) not in client.get(detail).content.decode()
    assert client.get(linked(sheet)).url == native(test)

    client.force_login(analyst)
    address = linked(sheet)
    assert address in client.get(detail).content.decode()
    response = client.get(address)
    form = response.context["form"]
    assert not form["value"].value() and not form["raw_reference"].value()
    assert {"reading_value", "less_than"}.isdisjoint(form.fields)
    assert "100.70" not in response.content.decode() and not response.context["reading_options"]
    assert f"{sheet.identifier} · revision {sheet.revision}" in response.content.decode()
    ordinary = client.get(entry(test)).context["form"]
    assert "less_than" in ordinary.fields and "worksheet_token" not in ordinary.fields
    fields = hidden(response) | {"raw_reference": "SYN-ENTRY-7", "value": "99.040"}
    result = client.post(address, fields)
    assert result.url == native(test)
    original = Observation.objects.get()
    assert original.value_text == "99.040" and original.worksheet_origin.worksheet == sheet
    assert address not in client.get(detail).content.decode()
    assert client.post(address, fields).url == native(test)
    correction = testing.correct_observation(
        actor=analyst,
        observation=original,
        raw_reference="SYN-ENTRY-8",
        reason="Correct transcription",
        value=Decimal("99.14"),
    )
    body = client.get(detail).content.decode()
    assert "Original observation" in body and "99.040" in body
    assert "Corrected in Testing" in body
    assert f"{native(test)}#observation-{original.pk}" in body
    test_page = client.get(native(test)).content.decode()
    label = f"Reviewed worksheet {sheet.identifier} · revision {sheet.revision}"
    assert test_page.count(label) == 1
    assert label in test_page.split(f'id="observation-{original.pk}"')[1].split("</tr>")[0]
    assert label not in test_page.split(f'id="observation-{correction.pk}"')[1].split("</tr>")[0]


def test_missing_stale_or_ambiguous_context_never_becomes_an_ordinary_entry(client, integrated):
    test = assign(integrated)
    sheet = reviewed(integrated, test)
    client.force_login(sheet.created_by)
    preview = hidden(client.get(linked(sheet)))
    fields = {"raw_reference": "SYN-ENTRY", "value": "100.2"}
    for query in ("", "?worksheet=", "?worksheet=-2", "?worksheet=4&worksheet=4"):
        assert client.post(entry(test) + query, fields | preview).url == native(test)
    for extra in (
        {"worksheet_token": ""},
        {"worksheet_token": "mismatch"},
        {"worksheet_token": [preview["worksheet_token"]] * 2},
        {"value": ["99.0", "101"]},
        {"value": ""},
        {"reading_value": "7"},
        {"less_than": "on"},
        {"input_other": "12"},
        {"qualifier": "<"},
    ):
        assert client.post(linked(sheet), fields | preview | extra).status_code == 422
    assert not Observation.objects.exists() and not ReadingOrigin.objects.exists()


def test_no_cross_test_reference_or_qualitative_entry(client, world):
    test, other = world["tests"]["assay"], world["tests"]["identity"]
    method_for(world, test)
    item = approved(world)
    sheet = reviewed(world, test, item)
    sibling = reviewed(world, other, item)
    client.force_login(sheet.created_by)
    fields = hidden(client.get(linked(sheet))) | {"raw_reference": "SYN-DATA", "value": "98"}
    assert client.post(f"{entry(other)}?worksheet={sheet.pk}", fields).status_code == 404
    assert client.post(linked(sibling), fields).url == native(other)
    assert "Record reading in Testing" not in client.get(url("detail", sibling)).content.decode()
    assert not Observation.objects.exists() and not ReadingOrigin.objects.exists()
