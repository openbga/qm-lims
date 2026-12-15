"""Linked references on the test, worksheet, signing forms and complete lot record."""

import json
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytical import gates
from analytical import services as testing
from analytical.views import reviewable_by
from catalog import services as catalog
from catalog.tests.test_decision_rules import guarded_line
from core.decision_rules import NON_BINARY
from core.models import ElectronicSignature
from reporting import services as reporting
from tests import test_reassessment as reassessment
from tests import test_stability_testing as stability
from tests.test_integrated_journey import PIN, approve, dispose
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_record_export import export, person, section, unpack
from tests.test_requirement_replacement import new_specification_version, replace
from tests.test_requirement_replacement import world as world  # noqa: F401
from tests.test_review_qualification import qualify
from worksheets import links, services
from worksheets.models import Worksheet
from worksheets.tests.test_links import (
    assign,
    batch_for,
    checklist,
    method_for,
    new_version,
    open_sheet,
    qc,
    record,
    signed,
    submit_native,
)
from worksheets.tests.test_records import signed as signing_fields
from worksheets.tests.test_records import url
from worksheets.tests.test_services import signatures, start

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("approved_issuer")]


def native(test):
    return reverse("analytical:test_detail", args=[test.pk])


def new(test):
    return f"{url('new')}?test={test.pk}"


def hidden(response):
    assert response.status_code == 200
    return {field.name: field.value() for field in response.context["form"].hidden_fields()}


def test_only_the_assigned_test_can_be_opened_from_testing(client, integrated):
    data = integrated
    people = data["people"]
    analyst = people["analyst"]
    test = assign(data)
    client.force_login(analyst)
    assert "Open guided worksheet" not in client.get(native(test)).content.decode()
    assert client.get(new(test)).url == native(test)
    item = checklist(data)
    assert new(test) in client.get(native(test)).content.decode()
    page = client.get(new(test))
    fields = hidden(page)
    assert (
        fields["sample"] == test.sample_id
        and fields["checklist"] == item.pk
        and fields["test"] == test.pk
    )
    assert fields["source_token"] == links.read(test.pk, item).token
    assert test.subject_text in page.content.decode()
    assert b'name="test"' in page.content
    posted = fields | {"title": "Guided filing reference", "reason": "Synthetic supporting record"}
    for key in ("sample", "checklist", "test"):
        for bad in ("", 0, posted[key] + 1, [posted[key], posted[key]]):
            assert client.post(new(test), posted | {key: bad}).status_code == 422
    for bad in ("", "0" * 64):
        assert client.post(new(test), posted | {"source_token": bad}).status_code == 422
    assert client.post(url("new"), posted).status_code == 422
    assert client.post(url("new"), dict(posted, checklist="")).status_code == 422
    for query in ("test=", "test=-1", "test=1&test=2", "test=2&sample=2", "test=1&checklist=1"):
        assert client.post(f"{url('new')}?{query}", posted).url == url("list")
    assert not Worksheet.objects.exists()
    client.force_login(people["receiver"])
    assert "Open guided worksheet" not in client.get(native(test)).content.decode()
    assert client.post(new(test), posted).url == native(test)
    client.force_login(people["reviewer"])
    assert client.post(new(test), posted).status_code == 403
    assert not Worksheet.objects.exists()
    client.force_login(analyst)
    response = client.post(new(test), posted)
    sheet = Worksheet.objects.get()
    assert response.url == url("detail", sheet)
    body = client.get(response.url).content.decode()
    assert native(test) in body and "Not evaluated" in body
    assert "Conforms" not in body
    assert url("entry", sheet) in body
    assert response.url in client.get(native(test)).content.decode()
    assert url("checklist", item) in client.get(native(test)).content.decode()
    assert native(test) in client.get(url("list")).content.decode()
    step = url("entry", sheet)
    form = hidden(client.get(step))
    assert client.post(step, form | {"note": "Located reference"}).url == response.url
    sheet.refresh_from_db()
    submit = url("submit", sheet)
    assert client.post(submit, signing_fields(analyst, sheet)).status_code == 422
    assert (
        client.post(submit, signing_fields(analyst, sheet) | hidden(client.get(submit))).url
        == response.url
    )
    assert signatures(sheet).count() == 1


def test_checklist_replacement_while_the_form_is_open_requires_a_new_choice(client, integrated):
    test = assign(integrated)
    old = checklist(integrated)
    client.force_login(integrated["people"]["analyst"])
    preview = hidden(client.get(new(test)))
    latest = checklist(integrated)
    assert preview["checklist"] == old.pk
    assert (
        client.post(new(test), preview | {"title": "Synthetic", "reason": "Check"}).status_code
        == 422
    )
    assert hidden(client.get(new(test)))["checklist"] == latest.pk
    assert not Worksheet.objects.exists()


def test_exact_test_links_exclude_sibling_and_sample_only_notes_with_bounded_reads(client, world):
    test = world["tests"]["assay"]
    sibling = world["tests"]["identity"]
    method_for(world, test)
    item = checklist(world)
    unrelated = start(world, item, sample=test.sample)
    first = open_sheet(world, test, item)
    client.force_login(world["people"]["analyst"])
    detail = native(test)
    body = client.get(detail).content.decode()
    assert url("detail", first) in body and url("detail", unrelated) not in body
    assert f"{item.identifier} · version {item.version}" in body
    assert url("detail", first) not in client.get(native(sibling)).content.decode()
    client.get(url("list"))
    with CaptureQueriesContext(connection) as initial:
        client.get(detail)
        client.get(url("list"))
    for number in range(3):
        open_sheet(world, test, item, title=f"Reference {number}")
    with CaptureQueriesContext(connection) as several:
        client.get(detail)
        client.get(url("list"))
    assert len(several) == len(initial)
    results = client.get(url("list"), {"q": test.label.lower()}).context["page_obj"]
    assert results.paginator.count == 4 and all(row.test_id == test.pk for row in results)
    assert not client.get(url("list"), {"q": sibling.label}).context["page_obj"]


def test_current_and_signed_qc_appear_before_corrections_on_every_signature(client, integrated):
    data = integrated
    new_version(data, checks=True)
    test = assign(data)
    item = checklist(data)
    analyst = data["people"]["analyst"]
    client.force_login(analyst)
    for link in (native(test), new(test)):
        body = client.get(link).content
        assert b"Preparation only" in body and b"A QC batch is required" in body
    sheet = open_sheet(data, test, item)
    first = record(sheet, deviation="Original filing gap", deviation_reason="Record pending")
    record(sheet, replaces=first.pk, correction_reason="File arrived", note="Reference corrected")
    detail = url("detail", sheet)
    submit = url("submit", sheet)
    batch = batch_for(data, test)
    refusal = client.get(submit)
    assert refusal.status_code == 403 and b'name="pin"' not in refusal.content
    for path in (detail, submit, url("cancel", sheet)):
        body = client.get(path).content.decode()
        assert "Preparation at entry" in body
        assert body.index("Synthetic control") < body.index("Original filing gap")
        assert "Missing" in body and "incomplete" in body
    passed = qc(data, batch, "99.80")
    page = client.get(submit)
    assert b"99.80 %" in page.content and b"Preparation at entry" in page.content
    submitted = signed(sheet, "submit")
    reviewer = data["people"]["reviewer"]
    client.force_login(reviewer)
    review = url("review", sheet)
    ret = url("return", sheet)
    form = hidden(client.get(review))
    valid = qc(data, batch, "98.50", passed)
    stale = client.post(review, signing_fields(reviewer, submitted) | form)
    assert stale.status_code == 422 and links.STALE in stale.content.decode()
    assert b"98.50 %" in stale.content and b"99.80 %" in stale.content
    qc(data, batch, "76.10", valid)
    for path in (review, ret, detail):
        page = client.get(path)
        body = page.content.decode()
        assert body.index("76.10 %") < body.index("Original filing gap")
        assert "99.80 %" in body and "Changed evidence" in body
        if path == review:
            assert page.status_code == 403 and b'name="pin"' not in page.content
        else:
            assert page.status_code == 200
    assert ret in body and review not in body
    fields = signing_fields(reviewer, submitted) | hidden(client.get(ret))
    assert client.post(ret, fields).url == detail
    sheet.refresh_from_db()
    assert sheet.state == "returned" and sheet.submission == submitted.submission
    batch.refresh_from_db()
    testing.reject_batch(
        actor=reviewer, pin=PIN, batch=batch, expected_revision=batch.revision, reason="Rejected"
    )
    body = client.get(detail).content.decode()
    assert "Invalidated" in body and "QC batch at return" in body
    assert "QC batch at submission" in body and "Current QC batch" in body


def test_native_failure_first_in_review_and_no_direct_actions_for_its_author(client, integrated):
    data = integrated
    people = data["people"]
    contributor = people["receiver"]
    contributor.groups.add(Group.objects.get(name="reviewer"))
    qualify(people, contributor, data["method"].method.code)
    test = assign(data)
    sheet = open_sheet(data, test, checklist(data))
    record(sheet, deviation="Filing issue", deviation_reason="Earlier copy")
    submitted = signed(sheet, "submit")
    failed, investigation = submit_native(data, test, value="93.60", who="receiver")
    linked = reverse("analytical:investigation_detail", args=[investigation.pk])
    detail = url("detail", sheet)
    review = url("review", sheet)
    ret = url("return", sheet)
    client.force_login(contributor)
    body = client.get(detail).content.decode()
    assert links.AUTHOR in body and review not in body and ret not in body
    for action in (review, ret):
        response = client.get(action)
        assert response.status_code == 403 and b'name="pin"' not in response.content
        fields = signing_fields(
            contributor, submitted, source_token=services.linked_source(submitted).token
        )
        assert client.post(action, fields).status_code == 403
    reviewer = people["reviewer"]
    client.force_login(reviewer)
    for path in (detail, review, ret):
        body = client.get(path).content.decode()
        assert "Unresolved" in body and linked in body
        assert body.index("Out of specification") < body.index("Filing issue")
        assert body.index("93.60 %") < body.index("Filing issue")
        assert "Result at submission" in body and "Not evaluated" in body
    assert list(reviewable_by(reviewer)) == [failed]
    assert not reviewable_by(contributor).exists()
    fields = signing_fields(reviewer, submitted) | hidden(client.get(review))
    assert client.post(review, fields).url == detail
    assert list(reviewable_by(reviewer)) == [failed] and not signatures(failed).exists()
    assert gates.lot_blockers(data["lot"])
    investigation.refresh_from_db()
    assert not investigation.outcome


def test_export_cites_only_linked_lot_and_preserves_issued_pdf(integrated, django_user_model):
    data = integrated
    people = data["people"]
    people["auditor"] = person(django_user_model, "auditor", "auditor")
    test = assign(data)
    item = checklist(data)
    sheet = open_sheet(data, test, item)
    record(sheet)
    start(data, title="UNRELATED-FREE-NOTE")
    native_result, _ = submit_native(data, test)
    submitted = signed(sheet, "submit")
    reviewed = signed(submitted, "review", people["reviewer"])
    assert reviewed.submission["linked_test"]["reportable"] == "100.20"
    testing.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=native_result,
        expected_revision=native_result.revision,
        reason="Reviewed",
    )
    lot = dispose(data, people["approver"])
    _, evidence_hash, blockers = reporting.preview(lot)
    assert not blockers
    report = reporting.issue_report(
        actor=people["approver"],
        pin=PIN,
        lot=lot,
        recipient="Synthetic recipient",
        evidence_hash=evidence_hash,
        reason="Issued",
    )
    version = report.versions.get(number=1)
    pdf = bytes(version.pdf)
    before = list(ElectronicSignature.objects.order_by("pk").values())
    _, _, files = unpack(export(data))
    package = json.loads(files["record.json"])
    [saved] = section(package, "worksheets")["records"]
    assert saved["id"] == sheet.pk and saved["fields"]["test"] == test.pk
    assert saved["fields"]["submission"]["linked_test"] == reviewed.submission["linked_test"]
    assert b"UNRELATED-FREE-NOTE" not in files["record.json"]
    assert all(row["outcome"] == "intact" for row in package["checks"])
    assert list(ElectronicSignature.objects.order_by("pk").values()) == before
    version.refresh_from_db()
    assert bytes(version.pdf) == pdf


def assert_detached(client, data, test):
    method_for(data, test)
    item = checklist(data)
    client.force_login(data["people"]["analyst"])
    assert new(test) not in client.get(native(test)).content.decode()
    assert client.get(new(test)).status_code == 404
    with pytest.raises(ValidationError, match="lot sample"):
        start(data, item, test=test, source_token="0" * 64)
    assert not Worksheet.objects.exists()


def test_pull_test_has_its_own_subject_even_under_the_same_method(client, integrated):
    data = integrated
    lot, _ = stability.released(data)
    study = stability.study_of(data, lot, stability.shelf_life_of(data))
    pull = stability.pull_of(data, study, 0)
    (test,) = testing.assign_pull_tests(
        actor=data["people"]["analyst"],
        pull=pull,
        reason="Assigned",
        criteria_hash=stability.shown_criteria(pull),
    )
    assert test.pull_id == pull.pk
    assert_detached(client, data, test)


def test_a_reassessment_sample_is_not_a_direct_lot_sample(client, django_user_model):
    data = reassessment.released_world(django_user_model)
    item = reassessment.begin(data)
    test = reassessment.assign(data, item)["identity"]
    assert test.reassessment_id == item.pk
    assert_detached(client, data, test)


def test_native_statement_and_reported_precision_survive_submission(client, integrated):
    data = integrated
    people = data["people"]
    actor = people["author"]
    spec = catalog.new_specification_revision(
        actor=actor,
        specification=data["spec"].specification,
        basis="Synthetic reference statement",
        effective_from=timezone.now(),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Updated reference",
    )
    catalog.remove_test_line(actor=actor, line=spec.tests.get(), reason="Replace synthetic line")
    guarded_line(people, spec, data["method"].method, decision_rule=NON_BINARY)
    data["spec"] = approve(spec, people["approver"])
    test = assign(data)
    sheet = open_sheet(data, test, checklist(data))
    record(sheet)
    submitted, inv = submit_native(data, test, value="95.43")
    assert inv is None and submitted.statement_label == "Conditional pass"
    assert submitted.reportable_with_unit == "95.4 %"
    signed_sheet = signed(sheet, "submit")
    assert signed_sheet.submission["linked_test"]["statement"] == submitted.statement_label
    client.force_login(people["reviewer"])
    for path in (url("detail", sheet), url("review", sheet)):
        assert "95.4 % · Conditional pass" in client.get(path).content.decode()


def test_signed_review_distinguishes_reassignment_from_a_changed_result(client, world):
    test = world["tests"]["identity"]
    method_for(world, test)
    sheet = open_sheet(world, test, checklist(world))
    record(sheet)
    submitted = signed(sheet, "submit")
    new_specification_version(world)
    replace(world)
    client.force_login(world["people"]["reviewer"])
    body = client.get(url("review", submitted)).content.decode()
    assert "Lot requirements reassigned" in body
    assert "Lot revision" in body and "Not evaluated" in body
    reviewed = signed(submitted, "review", world["people"]["reviewer"])
    original = reviewed.submission["linked_test"]
    current = reviewed.review_evidence["linked_test"]
    assert current["assignment"] != original["assignment"]
    assert current["requirement_hash"] == original["requirement_hash"]


def test_sample_unit_outcome_on_linked_worksheet():
    from worksheets import presentation

    record = {
        "reportable": "Unsatisfactory",
        "unit": "count",
        "unit_plan": {"n": 5},
        "conforms": False,
        "statement": "",
        "state": "reviewed",
    }
    evidence = {
        "outside": [{"replicate": 3, "value": "21"}],
        "corrections": [
            {
                "replicate": 3,
                "outside_limits": False,
                "recorded": "20",
                "corrected_to": "21",
                "reason": "Check synthetic source",
            }
        ],
    }
    assert presentation._result(record)["sub"] == "Unsatisfactory"
    reading, correction = presentation._exception_facts(record, evidence, str)
    assert reading[1]["sub"] == "Sample unit 3 · 21 count"
    assert correction[0].endswith("Sample unit 3")
    assert "20 count → 21 count" in correction[1]["text"]
