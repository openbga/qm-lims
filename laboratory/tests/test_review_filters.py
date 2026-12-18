"""The reviewer's own queues on the calibration and reagent lists: "Awaiting my acceptance" and
"Awaiting my release" hold exactly the records the signed-in reviewer may sign by the rule the
signing service applies, and nobody without the reviewer role gets any (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from laboratory import reagent_files, services
from laboratory.models import Calibration, ReagentLot
from laboratory.views import calibrations_to_accept, reagents_to_release

from .helpers import (
    PIN,
    accept_new_calibration,
    make_equipment,
    make_medium,
    make_reagent,
    make_solution,
    record_growth_check,
)

pytestmark = pytest.mark.django_db(transaction=True)

FAILING = [
    {
        "property": "counted",
        "organism": "Bacillus subtilis",
        "strain": "ATCC 6633",
        "incubation": "30–35 °C, 3 days",
        "inoculum": "50",
        "colonies": [20],
    }
]


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def holding(user, *roles):
    user.groups.add(*[Group.objects.get_or_create(name=role)[0] for role in roles])
    return user


def listed(client, user, name):
    client.force_login(user)
    response = client.get(reverse(name), {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    return page.paginator.count, {row.pk for row in page.object_list}


def calibrate(people, equipment, who):
    return services.record_calibration(
        actor=people[who],
        equipment=equipment,
        performed_at=timezone.now() - timedelta(hours=1),
        due_date=timezone.localdate() + timedelta(days=90),
        outcome="pass",
        standard_ref="CERT-SYN-1",
        certificate_ref="",
        certificate_url="",
        tolerance_note="Synthetic",
        reason="Synthetic calibration",
    )


def test_awaiting_my_acceptance_holds_the_calibrations_i_did_not_record(client, people):
    signer = holding(people["analyst2"], "reviewer")
    equipment = make_equipment(people, ready=False)
    own = calibrate(people, equipment, "analyst2")
    other = calibrate(people, equipment, "analyst")
    accepted = accept_new_calibration(people, equipment)

    found = calibrations_to_accept(signer)
    assert set(found) == {other}
    assert found.get().waiting_since == other.recorded_at
    # The list's awaiting choice still holds both; the reviewer's own choice only the one.
    for calibration in Calibration.objects.filter(state=Calibration.State.RECORDED):
        assert (calibration in found) == (calibration.recorded_by_id != signer.pk)
    assert accepted not in found
    assert listed(client, signer, "laboratory:calibration_list") == (1, {other.pk})
    assert set(calibrations_to_accept(people["reviewer"])) == {own, other}

    # Without the reviewer role, or with an inactive account, nothing.
    assert not calibrations_to_accept(people["analyst"]).exists()
    assert listed(client, people["analyst"], "laboratory:calibration_list") == (0, set())
    people["reviewer2"].is_active = False
    people["reviewer2"].save(update_fields=["is_active"])
    assert not calibrations_to_accept(people["reviewer2"]).exists()

    # The service agrees: it refuses the one left out and accepts the one listed.
    with pytest.raises(PermissionDenied, match="calibration you recorded"):
        services.accept_calibration(
            actor=signer, pin=PIN, calibration=own, expected_revision=own.revision, reason="x"
        )
    services.accept_calibration(
        actor=signer, pin=PIN, calibration=other, expected_revision=other.revision, reason="x"
    )
    assert not calibrations_to_accept(signer).exists()


def test_awaiting_my_release_leaves_out_every_lot_i_had_a_hand_in(client, people):
    signer = holding(people["analyst2"], "reviewer", "quality")
    crew = {**people, "signer": signer}
    today = timezone.localdate()

    recorded = make_reagent({**people, "analyst": signer}, "RG-MINE", release=False)
    opened = make_reagent(people, "RG-OPEN", release=False, in_use_days=10)
    services.open_reagent(
        actor=signer, reagent=opened, opened_on=today, expected_revision=fresh(opened).revision
    )
    filed = make_reagent(people, "RG-FILE", release=False)
    reagent_files.attach_certificate(
        actor=signer,
        reagent=filed,
        upload=SimpleUploadedFile("coa.pdf", b"Synthetic CoA", content_type="application/pdf"),
        description="CoA",
        expected_revision=filed.revision,
    )
    parent = make_reagent(people, "RG-PARENT")
    titrant = make_solution(people, "VS-1", parent=parent, release=False, volumetric=True)
    services.record_standardization(
        actor=signer,
        reagent=titrant,
        standardized_on=today,
        factor=Decimal("1.0023"),
        note="Against synthetic primary standard PS-1",
        expected_revision=fresh(titrant).revision,
    )
    checked = make_medium(people, "MED-CHECK")
    record_growth_check(crew, checked, who="signer")
    aside = make_medium(people, "MED-ASIDE")
    failed = record_growth_check(people, aside, FAILING)
    services.set_aside_growth_check(
        actor=signer,
        pin=PIN,
        check=failed,
        expected_revision=failed.revision,
        lot_revision=fresh(aside).revision,
        reason="Inoculum out of range",
    )
    # Others' certificate and checks do not keep the reviewer from releasing.
    free = make_reagent(people, "RG-FREE", release=False)
    reagent_files.attach_certificate(
        actor=people["analyst"],
        reagent=free,
        upload=SimpleUploadedFile("coa.pdf", b"Other CoA", content_type="application/pdf"),
        description="CoA",
        expected_revision=free.revision,
    )
    medium = make_medium(people, "MED-FREE")
    record_growth_check(people, medium)
    released = make_reagent(people, "RG-DONE")

    found = reagents_to_release(signer)
    assert set(found) == {free, medium}
    assert {lot.pk: lot.waiting_since for lot in found} == {
        free.pk: fresh(free).recorded_at,
        medium.pk: fresh(medium).recorded_at,
    }
    awaiting = ReagentLot.objects.filter(state=ReagentLot.State.RECEIVED)
    assert {recorded, opened, filed, titrant, checked, aside, free, medium} <= set(awaiting)
    for lot in awaiting:
        assert (lot in found) == (services.release_refusal(lot, signer) == "")
    assert released not in found and parent not in found
    assert listed(client, signer, "laboratory:reagent_list") == (2, {free.pk, medium.pk})
    # The reviewer who had a hand in none of them sees every lot awaiting release.
    assert set(reagents_to_release(people["reviewer"])) == set(awaiting)

    # Without the reviewer role, or with an inactive account, nothing.
    assert not reagents_to_release(people["analyst"]).exists()
    assert listed(client, people["analyst"], "laboratory:reagent_list") == (0, set())
    people["reviewer2"].is_active = False
    people["reviewer2"].save(update_fields=["is_active"])
    assert not reagents_to_release(people["reviewer2"]).exists()

    # The service agrees on a lot listed.
    services.release_reagent(
        actor=signer, pin=PIN, reagent=free, expected_revision=fresh(free).revision, reason="x"
    )
    assert free not in reagents_to_release(signer)
