"""The quality person's own queues on the qualification and contract laboratory lists
("Awaiting my approval") hold exactly the records the signed-in person may approve by the person
rules the signing service applies, whatever other roles they hold; and the reagent list's "Past
last day of use, stock left" holds the released lots past their last day that still have stock
counted (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from laboratory import contract, services
from laboratory.contract_views import laboratories_to_approve
from laboratory.models import ContractLaboratory, Qualification, ReagentLot
from laboratory.views import (
    qualifications_to_approve,
    reagents_past_use_with_stock,
)

from .helpers import (
    PIN,
    make_contract_laboratory,
    make_equipment,
    make_reagent,
    qualify_analyst,
    record_training,
)

pytestmark = pytest.mark.django_db(transaction=True)


def holding(user, *roles):
    user.groups.add(*[Group.objects.get_or_create(name=role)[0] for role in roles])
    return user


def listed(client, user, name, **params):
    client.force_login(user)
    response = client.get(reverse(name), {"status": "mine", **params})
    assert response.status_code == 200
    page = response.context["page_obj"]
    return page.paginator.count, {row.pk for row in page.object_list}


def qualification(actor, *, user=None, equipment=None, training=(), days=(-30, 365), **values):
    today = timezone.localdate()
    return services.record_qualification(
        actor=actor,
        user=user,
        equipment=equipment,
        training=list(training),
        activity=values.pop("activity", "HPLC-ASSAY"),
        scope_note="",
        evidence_ref="QUAL-SYN-1",
        evidence_url="",
        valid_from=today + timedelta(days=days[0]),
        valid_until=today + timedelta(days=days[1]),
        reason="Synthetic qualification evidence",
        **values,
    )


def approve(actor, record):
    return services.approve_qualification(
        actor=actor,
        pin=PIN,
        qualification=record,
        expected_revision=record.revision,
        reason="Independent approval",
    )


def test_awaiting_my_approval_holds_the_qualifications_i_may_approve(client, people):
    # One person holding every scientific role: none of them lifts a person rule.
    signer = holding(people["analyst2"], "quality", "reviewer")
    analyst = people["analyst"]
    own = qualification(signer, user=analyst, activity="OWN")
    about_me = qualification(people["reviewer"], user=signer, activity="ABOUT-ME")
    trained = record_training({**people, "signer": signer}, analyst, "TRAINED", recorder="signer")
    trained = services.acknowledge_training(
        actor=analyst,
        pin=PIN,
        training=trained,
        expected_revision=trained.revision,
        reason="I received this training",
    )
    relying = qualification(
        people["reviewer"], user=analyst, training=[trained], activity="TRAINED"
    )
    other = qualification(people["reviewer"], user=analyst, activity="OTHER")
    equipment = qualification(people["analyst"], equipment=make_equipment(people, ready=False))
    # Expired while it waits: the service refuses everyone, so it still waits and counts.
    expired = qualification(people["reviewer"], user=analyst, activity="LATE", days=(-60, -1))
    approved = qualify_analyst(people, analyst, "DONE")
    revoked = qualify_analyst(people, analyst, "GONE")
    services.revoke_qualification(
        actor=people["quality2"],
        pin=PIN,
        qualification=revoked,
        expected_revision=revoked.revision,
        reason="Synthetic withdrawal",
    )

    found = qualifications_to_approve(signer)
    assert set(found) == {other, equipment, expired}
    for row in found:
        assert row.waiting_since == row.recorded_at
    assert listed(client, signer, "laboratory:qualification_list") == (
        found.count(),
        {row.pk for row in found},
    )
    # The Person filter still applies: the signer's own qualifications are never theirs to sign.
    assert listed(client, signer, "laboratory:qualification_list", person="me") == (0, set())

    # Another quality person sees every one waiting, the signer's included.
    assert set(qualifications_to_approve(people["quality2"])) == {
        own,
        about_me,
        relying,
        other,
        equipment,
        expired,
    }
    assert approved not in qualifications_to_approve(people["quality2"])
    assert fresh_state(revoked) == Qualification.State.REVOKED

    # Without the quality role, or with an inactive account, nothing.
    for name in ("analyst", "reviewer"):
        assert not qualifications_to_approve(people[name]).exists()
    assert listed(client, people["reviewer"], "laboratory:qualification_list") == (0, set())
    people["quality2"].is_active = False
    people["quality2"].save(update_fields=["is_active"])
    assert not qualifications_to_approve(people["quality2"]).exists()

    # The service agrees on the people left out and signs the ones listed.
    for refused, message in (
        (own, "recorder and the qualified person"),
        (about_me, "recorder and the qualified person"),
        (relying, "You recorded training"),
    ):
        with pytest.raises(PermissionDenied, match=message):
            approve(signer, refused)
    with pytest.raises(ValidationError, match="already expired"):
        approve(signer, expired)
    approve(signer, other)
    approve(signer, equipment)
    assert set(qualifications_to_approve(signer)) == {expired}


def fresh_state(record):
    return type(record).objects.get(pk=record.pk).state


def contract_approval(actor, laboratory, method_code="HPLC-ASSAY"):
    today = timezone.localdate()
    return contract.record_contract_approval(
        actor=actor,
        laboratory=laboratory,
        method_code=method_code,
        scope_note="",
        evidence_ref="QAG-SYN-001 rev 1",
        evidence_url="",
        valid_from=today - timedelta(days=30),
        valid_until=today + timedelta(days=365),
        reason="Synthetic quality agreement",
    )


def sign_approval(actor, approval):
    return contract.approve_contract_approval(
        actor=actor,
        pin=PIN,
        approval=approval,
        expected_revision=approval.revision,
        reason="Independent approval",
    )


def test_awaiting_my_approval_holds_the_contract_laboratories_i_may_approve(client, people):
    signer = holding(people["quality2"], "analyst", "reviewer")
    recorder = people["quality"]
    waiting = make_contract_laboratory(people, "cl-syn-wait")
    first = contract_approval(recorder, waiting, "GC-RESIDUAL")
    contract_approval(recorder, waiting, "HPLC-ASSAY")
    mixed = make_contract_laboratory(people, "cl-syn-mixed")
    contract_approval(signer, mixed, "KF-WATER")
    later = contract_approval(recorder, mixed, "HPLC-ASSAY")
    own = make_contract_laboratory(people, "cl-syn-own")
    own_approval = contract_approval(signer, own)
    signed = make_contract_laboratory(people, "cl-syn-signed")
    sign_approval(signer, contract_approval(recorder, signed))
    revoked = make_contract_laboratory(people, "cl-syn-revoked")
    gone = sign_approval(signer, contract_approval(recorder, revoked))
    contract.revoke_contract_approval(
        actor=recorder, pin=PIN, approval=gone, expected_revision=gone.revision, reason="Ended"
    )

    found = laboratories_to_approve(signer)
    assert {row.code for row in found} == {"cl-syn-wait", "cl-syn-mixed"}
    since = {row.code: row.waiting_since for row in found}
    # The earliest of those the signer may approve; their own earlier one is not theirs.
    assert since == {"cl-syn-wait": first.recorded_at, "cl-syn-mixed": later.recorded_at}
    assert listed(client, signer, "laboratory:contract_laboratory_list") == (
        found.count(),
        {row.pk for row in found},
    )
    assert {row.code for row in laboratories_to_approve(recorder)} == {
        "cl-syn-mixed",
        "cl-syn-own",
    }
    for name in ("analyst", "reviewer"):
        assert not laboratories_to_approve(people[name]).exists()
    assert listed(client, people["reviewer"], "laboratory:contract_laboratory_list") == (0, set())
    recorder.is_active = False
    recorder.save(update_fields=["is_active"])
    assert not laboratories_to_approve(recorder).exists()
    assert ContractLaboratory.objects.count() == 5

    with pytest.raises(PermissionDenied, match="evidence you recorded"):
        sign_approval(signer, own_approval)


def test_reagent_list_shows_lots_past_their_last_day_with_stock_left(client, people, monkeypatch):
    stocked = make_reagent(
        people, "RG-LEFT", stock_quantity=Decimal("500"), stock_unit="mL", expiry_days=10
    )
    emptied = make_reagent(
        people, "RG-EMPTY", stock_quantity=Decimal("100"), stock_unit="mL", expiry_days=10
    )
    services.record_stock_use(
        actor=people["analyst"],
        reagent=emptied,
        quantity=Decimal("100"),
        unit="mL",
        note="Assay of synthetic lot S-1",
    )
    uncounted = make_reagent(people, "RG-UNCOUNTED", expiry_days=10)
    current = make_reagent(
        people, "RG-CURRENT", stock_quantity=Decimal("500"), stock_unit="mL", expiry_days=120
    )
    waiting = make_reagent(
        people,
        "RG-WAITING",
        stock_quantity=Decimal("500"),
        stock_unit="mL",
        expiry_days=10,
        release=False,
    )
    later = timezone.localdate() + timedelta(days=30)

    found = reagents_past_use_with_stock(later)
    assert set(found) == {stocked}
    assert found.get().stock_left == Decimal("500")
    # Past its last day too, but nothing is left (so it is used up) or nothing was ever counted.
    assert ReagentLot.objects.get(pk=emptied.pk).used_up_at is not None
    assert uncounted not in found and current not in found and waiting not in found

    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: later)
    client.force_login(people["analyst"])
    response = client.get(reverse("laboratory:reagent_list"), {"status": "expired_stock"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    assert page.paginator.count == found.count()
    assert {lot.pk for lot in page.object_list} == {lot.pk for lot in found}
    # The plain "Released but expired" choice still lists the lot never counted.
    response = client.get(reverse("laboratory:reagent_list"), {"status": "expired"})
    assert {lot.pk for lot in response.context["page_obj"].object_list} == {
        stocked.pk,
        uncounted.pk,
    }
