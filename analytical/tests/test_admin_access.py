"""Admin = see everything, change nothing scientific; admin plus a lab role is no bypass.

Every analytical route is listed below as either a read page or a mutation, and the lists
must cover the whole URL module. Each mutation URL points at a real record that a lab user
can reach (200 or a reasoned 302), so admin denials cannot pass on a missing ID.
"""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from analytical import isolates, rawdata, sample_use, services, urls
from analytical.models import (
    AnalyticalTest,
    Investigation,
    InvestigationEntry,
    Isolate,
    IsolateIdentification,
    Observation,
    QCBatch,
    QCResult,
    SampleUse,
    SampleUseWithdrawal,
)
from core.models import AuditEvent, ElectronicSignature, PINCredential
from core.services import set_pin
from nonconformances.models import Nonconformance
from quality.models import Lot
from quality.services import add_sample

from .conftest import PASSWORD, PIN, fresh, login, pass_qc, record, start, submit

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]

READ = {
    "test_list",
    "batch_list",
    "investigation_list",
    "isolate_list",
    "isolate_detail",
    "lot_testing",
    "test_detail",
    "batch_detail",
    "investigation_detail",
    "raw_file_download",
}
MUTATION_PAGES = {
    "observation_new",
    "observation_correct",
    "contract_result",
    "test_batch",
    "test_return",
    "test_review",
    "test_not_completed",
    "test_late_start",
    "batch_new",
    "qc_record",
    "qc_correct",
    "batch_reject",
    "entry_new",
    "escalate",
    "authorize",
    "conclude",
    "investigation_nonconformance",
    "raw_file_new",
    "import_new",
    "import_file",
    "plates_new",
    "plates_read",
    "plates_set_aside",
    "plates_correct",
    "isolate_new",
    "identification_record",
    "identification_review",
    "sample_use_new",
    "sample_use_withdraw",
}
# Read pages that also accept a scientific POST (assign tests, submit results).
POST_ON_READ = {"lot_testing", "test_detail"}
# POST-only endpoints that answer JSON (a reading from a connected instrument).
POST_ONLY = {"instrument_read", "test_start"}


def _user(django_user_model, name, *roles, superuser=False):
    make = (
        django_user_model.objects.create_superuser
        if superuser
        else (django_user_model.objects.create_user)
    )
    user = make(name, password=PASSWORD, first_name="Test", last_name=name.capitalize())
    for role in roles:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
    set_pin(actor=user, pin=PIN, password=PASSWORD)
    return user


@pytest.fixture
def world(people, assigned, batch, make_lot, django_user_model):
    """Real records in states where every action is offered to some lab role."""
    lot, sample, tests = assigned
    assay, identity = tests["assay"], tests["identity"]
    pass_qc(people, batch)
    services.assign_to_batch(actor=people["analyst"], test=assay, batch=batch, reason="Run")
    assay = record(people, assay, "100.0", "100.2")  # complete, not submitted: correct/submit
    identity = record(people, identity, "0.50")
    _, investigation = submit(people, identity)  # OOS: review offered, investigation open
    services.add_entry(
        actor=people["analyst"], investigation=investigation, kind="assessment", text="Checked"
    )
    failed = services.create_batch(
        actor=people["analyst2"], number="SYN-B2", method_code="SYN-HPLC", reason="Run"
    )
    services.record_qc(
        actor=people["analyst2"],
        batch=failed,
        check_code="blank",
        value=Decimal("0.30"),
        raw_reference="RUN-2 blank",
    )
    lot2, sample2 = make_lot("SYN-LOT-2")
    created, _ = services.assign_tests(actor=people["analyst"], sample=sample2, reason="Assign")
    tests2 = {t.test_code: t for t in created}
    spare = add_sample(
        actor=people["analyst"],
        lot=lot,
        reference="SYN-LOT-1-S2",
        collected_at=timezone.now(),
        reason="Synthetic sample",
    )
    raw = rawdata.attach_raw_file(
        actor=people["analyst"],
        test=tests2["assay"],
        upload=SimpleUploadedFile("export.csv", b"synthetic"),
        description="Export",
    )
    obs = Observation.objects.filter(test=assay).first()
    # A quantity of sample used by an open test, which can be withdrawn.
    used = sample_use.record_use(
        actor=people["analyst"],
        test=tests2["assay"],
        source="sample",
        quantity="2",
        quantity_unit="g",
        used_at=timezone.now(),
    )
    # A test counted on plates, with plates in the incubator.
    _, sample3 = make_lot("SYN-LOT-3", tests=("plate_tamc",))
    (plated,), _ = services.assign_tests(actor=people["analyst"], sample=sample3, reason="Assign")
    plate_set = start(people, plated)
    blank = QCResult.objects.get(batch=batch, check_code="blank")
    # An isolate of a presence or absence test, its identification awaiting review.
    _, sample4 = make_lot("SYN-LOT-4", tests=("pathogen",))
    (screened,), _ = services.assign_tests(actor=people["analyst"], sample=sample4, reason="Assign")
    isolate = isolates.record_isolate(
        actor=people["analyst"], test=screened, colony="Synthetic: suspect colony"
    )
    identification = isolates.record_identification(
        actor=people["analyst2"],
        isolate=isolate,
        expected_revision=1,
        level="genus",
        genus="Salmonella",
        species="",
        gram="negative",
        form="rods",
        method="biochemical",
        system="",
        confidence="",
        identified_on=timezone.localdate(),
        contract_laboratory=None,
        report_reference="",
        note="",
    )
    inv = investigation.pk
    w = {
        "lot": lot,
        "spare": spare,
        "assay": fresh(assay),
        "identity": fresh(identity),
        "unbatched": tests2["assay"],
        "unrecorded": tests2["identity"],
        "batch": batch,
        "failed": failed,
        "investigation": fresh(investigation),
        "isolate": fresh(isolate),
        "screened": screened,
        "admin": _user(django_user_model, "admin.only", "admin"),
        "lab": _user(django_user_model, "admin.lab", "admin", "analyst", "reviewer", "quality"),
    }
    w["read"] = {
        "test_list": reverse("analytical:test_list") + "?state=oos&q=SYN",
        "batch_list": reverse("analytical:batch_list"),
        "investigation_list": reverse("analytical:investigation_list") + "?state=all",
        "lot_testing": reverse("analytical:lot_testing", args=[lot.pk]),
        "test_detail": reverse("analytical:test_detail", args=[assay.pk]),
        "batch_detail": reverse("analytical:batch_detail", args=[batch.pk]),
        "investigation_detail": reverse("analytical:investigation_detail", args=[inv]),
        "raw_file_download": reverse("analytical:raw_file_download", args=[raw.pk]),
        "isolate_list": reverse("analytical:isolate_list") + "?status=awaiting_review",
        "isolate_detail": reverse("analytical:isolate_detail", args=[isolate.pk]),
    }
    review_post = {"signature_username": "admin.only", "pin": PIN, "reason": "Checked"}
    w["mutations"] = {
        "observation_new": (
            reverse("analytical:observation_new", args=[tests2["identity"].pk]),
            {"value": "1.00", "raw_reference": "NB-9"},
        ),
        "observation_correct": (
            reverse("analytical:observation_correct", args=[obs.pk]),
            {"value": "100.1", "raw_reference": "NB-9", "reason": "Typo"},
        ),
        "contract_result": (
            reverse("analytical:contract_result", args=[tests2["identity"].pk]),
            {
                "laboratory_id": "1",
                "report_number": "CLR-SYN-9",
                "report_date": timezone.localdate().isoformat(),
                "raw_reference": "DMS-SYN-9",
                "value_1": "1.00",
                "expected_revision": tests2["identity"].revision,
            },
        ),
        "test_batch": (
            reverse("analytical:test_batch", args=[tests2["assay"].pk]),
            {"batch": batch.pk, "reason": "Run"},
        ),
        "test_return": (
            reverse("analytical:test_return", args=[identity.pk]),
            {"expected_revision": fresh(identity).revision, "reason": "Fix"},
        ),
        "test_review": (
            reverse("analytical:test_review", args=[identity.pk]),
            {**review_post, "expected_revision": fresh(identity).revision},
        ),
        "test_not_completed": (
            reverse("analytical:test_not_completed", args=[tests2["identity"].pk]),
            {
                **review_post,
                "cause": "sample",
                "repeat": "same",
                "expected_revision": tests2["identity"].revision,
            },
        ),
        "test_late_start": (
            reverse("analytical:test_late_start", args=[identity.pk]),
            {**review_post, "expected_revision": fresh(identity).revision},
        ),
        "raw_file_new": (
            reverse("analytical:raw_file_new", args=[tests2["assay"].pk]),
            {"file": SimpleUploadedFile("again.csv", b"other"), "description": "Export"},
        ),
        "import_new": (
            reverse("analytical:import_new", args=[tests2["assay"].pk]),
            {"file": SimpleUploadedFile("run.csv", b"Sample ID,Area")},
        ),
        "import_file": (
            reverse("analytical:import_file", args=[tests2["assay"].pk, raw.pk]),
            {"raw_reference": "CDS-9", "expected_revision": tests2["assay"].revision},
        ),
        "plates_new": (
            reverse("analytical:plates_new", args=[plated.pk]),
            {
                "incubator_id": "4",
                "temperature": "32.0",
                "reagent_ids": ["1"],
                "factor_1": "10",
                "volume_1": "1",
                "plates_1": "2",
            },
        ),
        "plates_read": (
            reverse("analytical:plates_read", args=[plate_set.pk]),
            {
                "count_1_1": "1",
                "count_1_2": "2",
                "count_2_1": "0",
                "count_2_2": "0",
                "temperature": "32.0",
                "raw_reference": "MB-9",
            },
        ),
        "plates_set_aside": (
            reverse("analytical:plates_set_aside", args=[plate_set.pk]),
            {"reason": "Admin"},
        ),
        "plates_correct": (
            reverse("analytical:plates_correct", args=[obs.pk]),
            {"count_1_1": "1", "raw_reference": "MB-9", "reason": "Typo"},
        ),
        "batch_new": (
            reverse("analytical:batch_new"),
            {"number": "SYN-B9", "method_code": "SYN-HPLC", "reason": "Run"},
        ),
        "qc_record": (
            reverse("analytical:qc_record", args=[failed.pk, "control"]),
            {"value": "100.0", "raw_reference": "RUN-2 control"},
        ),
        "qc_correct": (
            reverse("analytical:qc_correct", args=[blank.pk]),
            {"value": "0.02", "raw_reference": "RUN-1 blank", "reason": "Typo"},
        ),
        "batch_reject": (
            reverse("analytical:batch_reject", args=[failed.pk]),
            {**review_post, "expected_revision": fresh(failed).revision},
        ),
        "entry_new": (
            reverse("analytical:entry_new", args=[inv]),
            {"kind": "evidence", "text": "Admin note", "external_reference": ""},
        ),
        "escalate": (
            reverse("analytical:escalate", args=[inv]),
            {"expected_revision": fresh(investigation).revision, "reason": "Escalate"},
        ),
        "authorize": (
            reverse("analytical:authorize", args=[inv]),
            {
                **review_post,
                "kind": "retest",
                "expected_revision": fresh(investigation).revision,
            },
        ),
        "conclude": (
            reverse("analytical:conclude", args=[inv]),
            {
                **review_post,
                "outcome": "confirmed",
                "assignable_cause": "",
                "expected_revision": fresh(investigation).revision,
            },
        ),
        "investigation_nonconformance": (
            reverse("analytical:investigation_nonconformance", args=[inv]),
            {
                "nonconformance_system": "Synthetic QMS",
                "nonconformance_number": "NC-ADMIN-1",
                "expected_revision": fresh(investigation).revision,
            },
        ),
        "isolate_new": (
            reverse("analytical:isolate_new", args=[screened.pk]),
            {"colony": "Admin colony"},
        ),
        "identification_record": (
            reverse("analytical:identification_record", args=[isolate.pk]),
            {
                "level": "genus",
                "genus": "Bacillus",
                "method": "maldi",
                "identified_on": timezone.localdate().isoformat(),
                "reason": "Admin",
                "expected_revision": fresh(isolate).revision,
            },
        ),
        "identification_review": (
            reverse("analytical:identification_review", args=[isolate.pk]),
            {
                **review_post,
                "identification": identification.pk,
                "expected_revision": identification.revision,
            },
        ),
        "sample_use_new": (
            reverse("analytical:sample_use_new", args=[tests2["identity"].pk]),
            {
                "source": "sample",
                "quantity": "1",
                "quantity_unit": "g",
                "used_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            },
        ),
        "sample_use_withdraw": (
            reverse("analytical:sample_use_withdraw", args=[used.pk]),
            {"reason": "Admin"},
        ),
    }
    w["read_posts"] = {
        "lot_testing": (w["read"]["lot_testing"], {"sample": spare.pk, "reason": "Assign"}),
        "test_detail": (
            w["read"]["test_detail"],
            {"expected_revision": fresh(assay).revision, "reason": "Results complete"},
        ),
    }
    return w


def _state():
    """Everything a scientific mutation or a failed signature attempt would change."""
    return {
        "events": AuditEvent.objects.count(),
        "signatures": ElectronicSignature.objects.count(),
        "observations": Observation.objects.count(),
        "qc": QCResult.objects.count(),
        "entries": InvestigationEntry.objects.count(),
        "nonconformances": Nonconformance.objects.count(),
        "sample_uses": SampleUse.objects.count(),
        "withdrawals": SampleUseWithdrawal.objects.count(),
        "isolates": sorted(Isolate.objects.values_list("pk", "revision")),
        "identifications": sorted(IsolateIdentification.objects.values_list("pk", "state")),
        "tests": sorted(AnalyticalTest.objects.values_list("pk", "state", "revision", "batch_id")),
        "batches": sorted(QCBatch.objects.values_list("pk", "state", "revision")),
        "investigations": sorted(Investigation.objects.values_list("pk", "phase", "revision")),
        "lots": sorted(Lot.objects.values_list("pk", "state", "revision")),
        "pin_failures": sorted(PINCredential.objects.values_list("user_id", "failures")),
    }


def test_route_lists_cover_every_analytical_url():
    names = {p.name for p in urls.urlpatterns}
    assert names == READ | MUTATION_PAGES | POST_ONLY
    assert not READ & MUTATION_PAGES and POST_ON_READ <= READ
    assert not POST_ONLY & (READ | MUTATION_PAGES)


def test_admin_reads_every_page_and_sees_no_scientific_actions(client, world):
    assert set(world["read"]) == READ and set(world["mutations"]) == MUTATION_PAGES
    login(client, world["admin"])
    pages = {}
    for name, url in world["read"].items():
        response = client.get(url)
        assert response.status_code == 200, name
        pages[name] = response.content.decode()
    extra = {
        "identity": reverse("analytical:test_detail", args=[world["identity"].pk]),
        "unbatched": reverse("analytical:test_detail", args=[world["unbatched"].pk]),
        "unrecorded": reverse("analytical:test_detail", args=[world["unrecorded"].pk]),
        "failed": reverse("analytical:batch_detail", args=[world["failed"].pk]),
        "screened": reverse("analytical:test_detail", args=[world["screened"].pk]),
    }
    for name, url in extra.items():
        response = client.get(url)
        assert response.status_code == 200, name
        pages[name] = response.content.decode()
    hidden = _action_markers(world)
    for page, markers in hidden.items():
        for marker in markers:
            assert marker not in pages[page], (page, marker)
    assert 'name="pin"' not in "".join(pages.values())

    # The same pages offer every action once a lab role is held alongside admin.
    login(client, world["lab"])
    for page, markers in hidden.items():
        url = world["read"].get(page) or extra[page]
        body = client.get(url).content.decode()
        for marker in markers:
            # A signed step the server would refuse now is not offered: its reason is shown
            # in the header instead (data-refused), which also proves the role sees it.
            refused = REFUSAL_NOTES.get(marker)
            assert marker in body or (refused and refused in body), (page, marker)


REFUSAL_NOTES = {}


def _action_markers(w):
    inv = w["investigation"].pk
    markers = {
        "lot_testing": ['name="sample"', "Assign required tests"],
        "batch_list": [reverse("analytical:batch_new")],
        "test_detail": [
            "Submit for review",
            reverse("analytical:observation_correct", args=[w["assay"].observations.first().pk]),
        ],
        "identity": [reverse("analytical:test_review", args=[w["identity"].pk])],
        "unbatched": [
            reverse("analytical:test_batch", args=[w["unbatched"].pk]),
            reverse("analytical:sample_use_new", args=[w["unbatched"].pk]),
            reverse(
                "analytical:sample_use_withdraw",
                args=[SampleUse.objects.get(test=w["unbatched"]).pk],
            ),
        ],
        "unrecorded": [
            reverse("analytical:observation_new", args=[w["unrecorded"].pk]),
            reverse("analytical:contract_result", args=[w["unrecorded"].pk]),
        ],
        "batch_detail": [
            reverse(
                "analytical:qc_correct",
                args=[QCResult.objects.get(batch=w["batch"], check_code="blank").pk],
            )
        ],
        "failed": [
            reverse("analytical:batch_reject", args=[w["failed"].pk]),
            reverse("analytical:qc_record", args=[w["failed"].pk, "control"]),
        ],
        "isolate_detail": [
            reverse("analytical:identification_record", args=[w["isolate"].pk]),
            reverse("analytical:identification_review", args=[w["isolate"].pk]),
        ],
        "screened": [reverse("analytical:isolate_new", args=[w["screened"].pk])],
        "investigation_detail": [
            reverse("analytical:entry_new", args=[inv]),
            reverse("analytical:escalate", args=[inv]),
            reverse("analytical:authorize", args=[inv]),
            reverse("analytical:conclude", args=[inv]),
            reverse("analytical:investigation_nonconformance", args=[inv]),
        ],
    }
    REFUSAL_NOTES.update(
        {
            reverse("analytical:authorize", args=[inv]): 'data-refused="authorize"',
            reverse("analytical:conclude", args=[inv]): 'data-refused="conclude"',
        }
    )
    return markers


def test_admin_cannot_open_or_post_any_scientific_mutation(client, world, django_user_model):
    # Each target is a real, reachable record: a lab user is not refused or sent to a 404.
    login(client, world["lab"])
    for name, (url, _) in world["mutations"].items():
        assert client.get(url).status_code in (200, 302), name

    root = _user(django_user_model, "root.only", superuser=True)  # no implicit lab role
    for actor in (world["admin"], root):
        login(client, actor)
        before = _state()
        for name, (url, data) in world["mutations"].items():
            assert client.get(url).status_code == 403, (actor, name)
            assert client.post(url, data).status_code == 403, (actor, name)
        for name, (url, data) in world["read_posts"].items():
            assert client.post(url, data).status_code == 403, (actor, name)
        read_url = world["mutations"]["import_new"][0].replace("/import/", "/readings/")
        assert client.get(read_url).status_code == 405, actor
        assert client.post(read_url, {"target": "value", "connection": "1"}).status_code == 403
        start_url = reverse("analytical:test_start", args=[world["unrecorded"].pk])
        assert client.post(start_url, {"expected_revision": "1"}).status_code == 403
        assert _state() == before, actor
    assert not AnalyticalTest.objects.filter(sample=world["spare"]).exists()


def test_admin_with_lab_roles_keeps_independence(client, people, world):
    """Multi-role admin can act, but never review or decide on their own work."""
    lab = world["lab"]
    test = world["unrecorded"]
    login(client, lab)
    response = client.post(
        reverse("analytical:observation_new", args=[test.pk]),
        {"value": "1.00", "raw_reference": "NB-7"},
    )
    assert response.status_code == 302 and fresh(test).current_observations().count() == 1
    response = client.post(
        reverse("analytical:test_detail", args=[test.pk]),
        {"expected_revision": fresh(test).revision, "reason": "Results complete"},
    )
    assert response.status_code == 302 and fresh(test).state == "submitted"
    before = _state()
    response = client.get(reverse("analytical:test_review", args=[test.pk]))
    assert response.status_code == 302
    page = client.get(response.url).content.decode()
    assert "You cannot review your own test." in page and 'name="pin"' not in page
    response = client.post(
        reverse("analytical:test_review", args=[test.pk]),
        {
            "signature_username": "admin.lab",
            "pin": PIN,
            "reason": "Self",
            "expected_revision": fresh(test).revision,
        },
    )
    assert response.status_code == 302 and fresh(test).state == "submitted"
    assert _state() == before
    with pytest.raises(ValidationError, match="your own test"):
        services.review_test(
            actor=lab,
            pin=PIN,
            test=fresh(test),
            expected_revision=fresh(test).revision,
            reason="Self",
        )
