"""Pages, permissions and the complete record of a lot with supplemental worksheets."""

import json

import pytest
from django.urls import reverse

from core.models import AuditEvent, ElectronicSignature
from quality.models import Lot
from tests.test_integrated_journey import PIN, assign_and_sample
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_record_export import export, section, unpack
from tests.test_lot_record_export import released as released  # noqa: F401
from worksheets.models import Checklist, Entry, Worksheet
from worksheets.tests.test_services import (
    STEPS,
    add,
    authorize,
    draft,
    ready_equipment,
    sign,
    start,
)

pytestmark = pytest.mark.django_db(transaction=True)


def url(name, *args):
    return reverse(f"worksheets:{name}", args=[obj.pk for obj in args])


def signed(actor, item, **changes):
    return {
        "expected_revision": item.revision,
        "reason": "Synthetic review",
        "pin": PIN,
        "signature_username": actor.username,
        **changes,
    }


def test_checklist_creation_approval_and_opening_check_identity_version_and_access(
    client, integrated
):
    data = integrated
    author, quality = data["people"]["analyst"], data["people"]["approver"]
    assert client.get(url("list")).status_code == 302
    client.force_login(author)
    assert url("checklist_new") in client.get(url("checklists")).content.decode()
    response = client.post(
        url("checklist_new"),
        {
            "method": data["method"].pk,
            "steps": STEPS,
            "reason": "Synthetic checklist",
        },
    )
    item = Checklist.objects.get()
    assert response.url == url("checklist", item)
    approve = url("approve", item)
    body = client.get(response.url).content.decode()
    assert item.identifier in body and approve not in body
    refused = client.get(approve)
    assert refused.status_code == 403 and b'name="pin"' not in refused.content
    assert client.post(approve, signed(author, item)).status_code == 403
    sheet_data = {"checklist": item.pk, "title": "Filing check", "reason": "Synthetic record"}
    assert client.post(url("new"), sheet_data).status_code == 422

    client.force_login(quality)
    assert approve in client.get(url("checklist", item)).content.decode()
    signing = client.get(approve)
    assert all(line in signing.content.decode() for line in STEPS.splitlines())
    wrong = client.post(approve, signed(quality, item, signature_username=author.username))
    assert wrong.status_code == 422 and PIN not in wrong.content.decode()
    assert AuditEvent.objects.filter(actor=quality, action="signature.identity_denied").exists()
    assert client.post(approve, signed(quality, item)).url == url("checklist", item)
    assert "checklist_approved" in client.get(url("checklist", item)).content.decode()
    assert client.get(url("new")).status_code == 403
    client.force_login(author)
    selected = f"{url('new')}?checklist={item.pk}"
    assert selected in client.get(url("checklist", item)).content.decode()
    assert client.get(selected).context["form"]["checklist"].value() == item.pk
    assert client.get(url("new"), {"checklist": "bad"}).url == url("checklists")
    assert client.post(url("new"), sheet_data).url == url("detail", Worksheet.objects.get())
    assert (
        client.get(url("checklists"), {"q": item.identifier.lower()})
        .context["page_obj"]
        .paginator.count
        == 1
    )

    assert (
        client.get(url("checklists"), {"q": data["method"].document_ref})
        .context["page_obj"]
        .paginator.count
        == 1
    )
    assert client.get(url("list"), {"mode": "free"}).context["page_obj"].paginator.count == 0
    for word in ("filing", data["method"].method.code, Worksheet.objects.get().identifier):
        response = client.get(url("list"), {"q": word, "mode": "guided", "status": "open"})
        assert response.context["page_obj"].paginator.count == 1


def test_a_full_checklist_accepts_browser_line_endings(client, integrated):
    client.force_login(integrated["people"]["analyst"])
    labels = [f"{index:03d}".ljust(200, "x") for index in range(1, 101)]
    response = client.post(
        url("checklist_new"),
        {
            "method": integrated["method"].pk,
            "steps": "\r\n".join(labels),
            "reason": "Synthetic full-length labels",
        },
    )
    item = Checklist.objects.get()
    assert response.url == url("checklist", item)
    assert item.steps == labels


def test_entry_correction_and_signed_return_show_the_full_history(client, integrated):
    owner = integrated["people"]["analyst"]
    reviewer = integrated["people"]["reviewer"]
    sheet = start(integrated)
    detail, entry, submit = [url(action, sheet) for action in ("detail", "entry", "submit")]
    client.force_login(owner)
    assert entry in client.get(detail).content.decode()
    assert submit not in client.get(detail).content.decode()
    assert client.get(submit).status_code == 403
    data = {
        "expected_revision": 1,
        "number": 1,
        "note": "Original note",
        "deviation": "Earlier reference",
    }
    assert client.post(entry, data).status_code == 422
    data["deviation_reason"] = "Document moved"
    assert client.post(entry, data).url == detail
    assert client.post(entry, data).status_code == 422
    first = Entry.objects.get()
    sheet.refresh_from_db()
    assert submit in client.get(detail).content.decode()
    assert client.post(submit, signed(owner, sheet)).url == detail
    sheet.refresh_from_db()
    review = url("review", sheet)
    refused = client.get(review)
    assert refused.status_code == 403 and b'name="pin"' not in refused.content
    assert client.post(review, signed(owner, sheet)).status_code == 403

    client.force_login(reviewer)
    assert client.get(entry).status_code == 403
    assert client.post(submit, signed(reviewer, sheet)).status_code == 403
    assert "Document moved" in client.get(review).content.decode()
    assert (
        client.post(
            url("return", sheet), signed(reviewer, sheet, reason="Correct the reference")
        ).url
        == detail
    )
    sheet.refresh_from_db()
    client.force_login(owner)
    assert "Correct the reference" in client.get(detail).content.decode()
    assert client.get(submit).status_code == 403
    correct = url("correct", sheet, first)
    form = client.get(correct).context["form"]
    assert form["note"].value() == "Original note"
    assert not form["correction_reason"].value()
    changed = {"number": 1, "expected_revision": sheet.revision, "note": "Updated <file>"}
    assert client.post(correct, changed).status_code == 422
    assert client.post(correct, changed | {"correction_reason": "Reference replaced"}).url == detail
    assert client.get(correct).url == detail
    body = client.get(detail).content.decode()
    assert (
        "Original note" in body and "Updated &lt;file&gt;" in body and "Reference replaced" in body
    )
    assert body.index("Deviations and corrections") < body.index('id="entries-heading"')
    sheet.refresh_from_db()
    assert client.post(submit, signed(owner, sheet)).url == detail
    sheet.refresh_from_db()
    client.force_login(reviewer)
    assert client.post(review, signed(reviewer, sheet)).url == detail
    client.force_login(owner)
    finished = client.get(detail).content.decode()
    assert "worksheet_reviewed" in finished
    assert entry not in finished and correct not in finished and submit not in finished


def test_guided_step_and_failed_direct_actions_keep_the_original(client, integrated):
    people = integrated["people"]
    checklist = authorize(integrated)
    sheet = start(integrated, checklist)
    detail = url("detail", sheet)
    entry = url("entry", sheet)
    client.force_login(people["analyst"])
    assert "Confirm the record identifier" in client.get(detail).content.decode()
    assert client.get(entry).context["form"]["number"].value() == 1
    data = {"number": 1, "expected_revision": 1, "note": "Synthetic reference"}
    assert client.post(entry, data | {"number": 2}).status_code == 422
    assert client.post(entry, data).url == detail
    assert "Record the document location" in client.get(detail).content.decode()
    row = Entry.objects.get()
    assert url("correct", sheet, row) in client.get(detail).content.decode()
    client.force_login(people["receiver"])
    assert client.post(entry, data | {"number": 2, "expected_revision": 2}).url == detail
    assert client.post(url("cancel", sheet), signed(people["receiver"], sheet)).status_code == 403
    assert Entry.objects.count() == 1
    client.force_login(people["analyst"])
    sheet.refresh_from_db()
    assert client.post(url("cancel", sheet), signed(people["analyst"], sheet)).url == detail
    assert "worksheet_cancelled" in client.get(detail).content.decode()
    assert client.post(entry, data).url == detail
    assert Entry.objects.count() == 1


def test_an_unprivileged_account_cannot_browse_or_write(client, integrated, django_user_model):
    user = django_user_model.objects.create_user("synthetic_no_roles", is_superuser=True)
    sheet = start(integrated)
    row = add(sheet, 1)
    guide = draft(integrated)
    client.force_login(user)
    for route in (url("list"), url("checklists"), url("detail", sheet), url("checklist", guide)):
        assert client.get(route).status_code == 403
        assert client.post(route, {}).status_code == 405
    forms = [url("new"), url("checklist_new"), url("approve", guide), url("correct", sheet, row)]
    forms.extend(url(action, sheet) for action in ("entry", "submit", "review", "return", "cancel"))
    for route in forms:
        assert client.get(route).status_code == 403
        assert client.post(route, {}).status_code == 403
        assert client.delete(route).status_code == 405
    assert Entry.objects.count() == 1 and Worksheet.objects.count() == 1


def test_sample_reference_is_optional_and_links_the_correct_lot(client, integrated):
    sample = assign_and_sample(integrated)
    actor = integrated["people"]["analyst"]
    client.force_login(actor)
    data = {"title": "Synthetic archive", "reason": "Synthetic sample context"}
    assert client.post(url("new"), data | {"sample": sample.pk + 200}).status_code == 422
    response = client.post(url("new"), data | {"sample": sample.pk})
    sheet = Worksheet.objects.get()
    assert response.url == url("detail", sheet)
    lot = reverse("quality:lot_detail", args=[sample.lot_id])
    assert lot in client.get(response.url).content.decode()
    assert response.url in client.get(lot).content.decode()
    for q in (sample.reference, sample.lot.number):
        assert response.url in client.get(url("list"), {"q": q}).content.decode()
        options = client.get(reverse("core:lookup", args=["worksheet-samples"]), {"q": q}).json()
        assert options["results"][0]["text"] == sample.reference


def test_signed_or_issued_lot_is_unchanged_and_worksheet_record_exports_in_full(client, released):
    data = released
    lot, test = data["lot"], data["test"]
    users = data["people"]
    equipment = ready_equipment(users)
    lot_before = Lot.objects.values().get(pk=lot.pk)
    result_before = type(test).objects.values().get(pk=test.pk)
    signatures = list(ElectronicSignature.objects.order_by("pk").values())
    certificate = data["report"].versions.get(number=1)
    issued = bytes(certificate.pdf)
    unrelated = start(data, title="UNRELATED-FREE-NOTE")
    add(unrelated, 1)
    free = start(data, sample=test.sample)
    first = add(free, 1)
    free.refresh_from_db()
    changed = add(
        free, 1, replaces=first.pk, note="Updated note", correction_reason="Filing correction"
    )
    guided = start(
        data, authorize(data, draft(data, steps="Confirm the reference")), sample=test.sample
    )
    entry = add(guided, 1, equipment_ids=[equipment.pk])
    guided.refresh_from_db()
    submitted = sign(guided, "submit")
    sign(submitted, "review", users["reviewer"])
    client.force_login(users["auditor"])
    body = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    assert url("detail", free) in body and url("detail", guided) in body
    assert url("detail", unrelated) not in body
    assert client.get(url("detail", guided)).status_code == 200
    assert client.get(url("new")).status_code == 403

    _, _, files = unpack(export(data))
    package = json.loads(files["record.json"])
    assert "UNRELATED-FREE-NOTE" not in files["record.json"].decode()
    assert [r["id"] for r in section(package, "worksheets")["records"]] == [free.pk, guided.pk]
    entries = section(package, "worksheet_entries")["records"]
    assert [r["id"] for r in entries] == [first.pk, changed.pk, entry.pk]
    assert entries[1]["fields"]["replaces"] == first.pk
    uses = section(package, "resource_uses")["records"]
    assert [r["id"] for r in uses] == [entry.eligibility["equipment"][0]["use"]]
    assert uses[0]["fields"]["context_type"] == "worksheets.worksheet"
    assert uses[0]["fields"]["context_id"] == str(guided.pk)
    assert uses[0]["fields"]["equipment"] == equipment.pk
    signed_actions = {r["fields"]["meaning"] for r in package["signatures"]}
    assert {"checklist_approved", "worksheet_submitted", "worksheet_reviewed"} <= signed_actions
    assert any(r["fields"]["action"] == "worksheet.entry_corrected" for r in package["audit_trail"])
    assert all(c["outcome"] == "intact" for c in package["checks"])
    assert Lot.objects.values().get(pk=lot.pk) == lot_before
    assert type(test).objects.values().get(pk=test.pk) == result_before
    assert (
        list(
            ElectronicSignature.objects.exclude(object_type__startswith="worksheets.")
            .order_by("pk")
            .values()
        )
        == signatures
    )
    certificate.refresh_from_db()
    assert bytes(certificate.pdf) == issued
